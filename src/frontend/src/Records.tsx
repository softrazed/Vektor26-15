import { useEffect, useState } from 'react'
import type { FormEvent } from 'react'
import { api, dateLabel, messageOf, sections } from './api'
import type { FarmData, FarmRecord, Kind } from './api'
import { Failure, Modal, PageHeader } from './ui'

type Field = {
  key: string
  label: string
  type?: 'text' | 'textarea' | 'date' | 'number' | 'money' | 'product' | 'status'
  optional?: boolean
  min?: number
}

const fields: Record<Kind, Field[]> = {
  products: [
    { key: 'name', label: 'Название' },
    { key: 'description', label: 'Описание', type: 'textarea', optional: true },
    { key: 'stock', label: 'Остаток, шт.', type: 'number' },
    { key: 'price', label: 'Цена, ₽', type: 'money' },
  ],
  sales: [
    { key: 'product_id', label: 'Товар', type: 'product' },
    { key: 'day', label: 'Дата', type: 'date' },
    { key: 'quantity', label: 'Количество, шт.', type: 'number', min: 1 },
    { key: 'revenue', label: 'Выручка, ₽', type: 'money' },
  ],
  promotions: [
    { key: 'name', label: 'Название' },
    { key: 'product_id', label: 'Товар', type: 'product' },
    { key: 'starts', label: 'Начало', type: 'date' },
    { key: 'ends', label: 'Окончание', type: 'date' },
    { key: 'status', label: 'Статус', type: 'status' },
  ],
  segments: [
    { key: 'name', label: 'Название сегмента' },
    { key: 'customers', label: 'Покупателей', type: 'number' },
    { key: 'repeat_customers', label: 'Повторных покупателей', type: 'number' },
    { key: 'follow_up', label: 'План работы', type: 'textarea', optional: true },
  ],
}

const statuses: Record<string, string> = {
  planned: 'Запланирована',
  ready: 'Готова',
  completed: 'Завершена',
}

function RecordField({ field, row, products }: { field: Field; row?: FarmRecord; products: FarmRecord[] }) {
  const value = row?.[field.key]
  const props = { name: field.key, defaultValue: value, required: !field.optional }
  const numeric = field.type === 'number' || field.type === 'money'
  return (
    <label>
      {field.label}
      {field.type === 'textarea' ? <textarea {...props} rows={3} maxLength={1500} />
        : field.type === 'product' ? (
          <select {...props} defaultValue={value ?? ''}>
            <option value="" disabled>Выберите товар</option>
            {products.map((product) => <option key={product.id} value={product.id}>{product.name}</option>)}
          </select>
        ) : field.type === 'status' ? (
          <select {...props}>
            {Object.entries(statuses).map(([id, label]) => <option key={id} value={id}>{label}</option>)}
          </select>
        ) : (
          <input
            {...props}
            type={numeric ? 'number' : field.type || 'text'}
            min={numeric ? field.min ?? 0 : undefined}
            max={numeric ? 1000000000 : undefined}
            step={field.type === 'money' ? '0.01' : undefined}
            maxLength={!field.type || field.type === 'text' ? 120 : undefined}
          />
        )}
    </label>
  )
}

function fieldValue(field: Field, row: FarmRecord, products: FarmRecord[]): string {
  const value = row[field.key]
  if (value === undefined || value === '') return '—'
  if (field.type === 'product') return String(products.find((item) => item.id === value)?.name ?? '—')
  if (field.type === 'status') return statuses[String(value)] ?? '—'
  if (field.type === 'date') return dateLabel(String(value))
  if (typeof value === 'number') return new Intl.NumberFormat('ru').format(value)
  return value
}

export function Records({ kind }: { kind: Kind }) {
  const [data, setData] = useState<FarmData>()
  const [error, setError] = useState('')
  const [formError, setFormError] = useState('')
  const [editing, setEditing] = useState<{ row?: FarmRecord; remove?: boolean }>()
  const [busy, setBusy] = useState(false)
  const load = () => api<FarmData>('/data').then(setData).catch((err) => setError(messageOf(err)))
  useEffect(() => { void load() }, [])

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (!editing || busy) return
    const values = new FormData(event.currentTarget)
    const path = '/data/' + kind + (editing.row ? '/' + editing.row.id : '')
    setBusy(true)
    setFormError('')
    try {
      if (editing.remove) await api(path, 'DELETE')
      else {
        const payload = Object.fromEntries(fields[kind].map((field) => {
          const value = values.get(field.key)
          return [field.key, field.type === 'number' || field.type === 'money' ? Number(value) : value]
        }))
        await api(path, editing.row ? 'PUT' : 'POST', payload)
      }
      setEditing(undefined)
      await load()
    } catch (err) {
      setFormError(messageOf(err))
    } finally {
      setBusy(false)
    }
  }

  function open(row?: FarmRecord, remove = false) {
    setFormError('')
    setEditing({ row, remove })
  }

  const products = data?.products ?? []
  const needsProduct = (kind === 'sales' || kind === 'promotions') && products.length === 0

  return (
    <>
      <PageHeader title={sections[kind]}>
        {kind === 'segments' && 'Учитывайте группы покупателей и повторные покупки в агрегированном виде.'}
      </PageHeader>
      <Failure error={error} />
      {error && <button className="btn-secondary mt-3" onClick={() => { setError(''); void load() }}>Обновить</button>}
      {data && (
        <>
          <div className="mb-4">
            {needsProduct ? <a href="#products" className="btn-secondary">Сначала добавьте товар</a>
              : <button className="btn-primary" onClick={() => open()}>Добавить запись</button>}
          </div>
          {data[kind].length === 0 && <p className="panel text-sm text-stone-600">Записей пока нет.</p>}
          <div className="grid gap-3 md:grid-cols-2">
            {data[kind].map((row) => (
              <article className="panel" key={row.id}>
                <dl className="grid gap-2 text-sm sm:grid-cols-2">
                  {fields[kind].map((field) => (
                    <div className={field.type === 'textarea' ? 'sm:col-span-2' : ''} key={field.key}>
                      <dt className="font-medium">{field.label}</dt>
                      <dd className="mt-0.5 whitespace-pre-wrap break-words text-stone-600">{fieldValue(field, row, products)}</dd>
                    </div>
                  ))}
                  {kind === 'products' && row.sales_review && (
                    <div className="sm:col-span-2">
                      <dt className="font-medium">Заметка о проверке продаж</dt>
                      <dd className="mt-0.5 whitespace-pre-wrap break-words text-stone-600">{row.sales_review}</dd>
                    </div>
                  )}
                </dl>
                <div className="mt-4 flex flex-wrap gap-2">
                  <button className="btn-secondary" onClick={() => open(row)}>Редактировать</button>
                  <button className="btn-quiet" onClick={() => open(row, true)}>Удалить</button>
                </div>
              </article>
            ))}
          </div>
        </>
      )}
      {!data && !error && <p>Загружаем записи…</p>}
      {editing && (
        <Modal title={editing.remove ? 'Удалить запись' : editing.row ? 'Редактировать запись' : 'Добавить запись'} close={() => setEditing(undefined)} busy={busy}>
          <form onSubmit={submit} className="grid gap-4">
            {editing.remove ? <p className="text-sm text-stone-600">Запись будет удалена из кабинета.</p>
              : fields[kind].map((field) => <RecordField key={field.key} field={field} row={editing.row} products={products} />)}
            <Failure error={formError} />
            <div className="flex flex-wrap gap-2">
              <button className="btn-primary" disabled={busy}>{editing.remove ? 'Удалить' : 'Сохранить'}</button>
              <button className="btn-secondary" type="button" disabled={busy} onClick={() => setEditing(undefined)}>Отмена</button>
            </div>
          </form>
        </Modal>
      )}
    </>
  )
}
