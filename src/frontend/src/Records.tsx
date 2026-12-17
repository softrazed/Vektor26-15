import { useEffect, useState } from 'react'
import type { FormEvent } from 'react'
import { api, messageOf, sections } from './api'
import type { FarmData, FarmRecord, Kind } from './api'
import { Icon } from './icons'
import { promotionStatuses, RecordViews } from './RecordViews'
import { EmptyState, Failure, Modal, PageHeader } from './ui'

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

const copy = {
  products: { description: 'Цены, остатки и описания товаров вашей фермы.', add: 'Добавить товар', empty: 'Товаров пока нет', hint: 'Добавьте первый товар, чтобы вести остатки и записывать продажи.' },
  sales: { description: 'Продажи из файлов и записи, внесённые в кабинет фермы.', add: 'Добавить продажу', empty: 'Продаж пока нет', hint: 'Загрузите заказы или добавьте продажу вручную.' },
  promotions: { description: 'Даты запуска и готовность ваших акций.', add: 'Добавить акцию', empty: 'Акций пока нет', hint: 'Выберите товар и даты, чтобы запланировать акцию.' },
  segments: { description: 'Группы покупателей и повторные покупки в агрегированном виде.', add: 'Добавить сегмент', empty: 'Сегментов пока нет', hint: 'Добавьте группу и укажите, сколько покупателей возвращались за покупками.' },
}

function RecordField({ field, row, products }: { field: Field; row?: FarmRecord; products: FarmRecord[] }) {
  const value = row?.[field.key] == null ? undefined : String(row[field.key])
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
            {Object.entries(promotionStatuses).map(([id, label]) => <option key={id} value={id}>{label}</option>)}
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

  const products = (data?.products ?? []).filter((row) => !row.catalog_missing && (kind !== 'sales' || row.source !== 'marketplace'))
  const needsProduct = (kind === 'sales' || kind === 'promotions') && products.length === 0
  const content = copy[kind]
  const action = needsProduct ? (
    <a href="#products" className="btn-secondary">Сначала добавьте товар <Icon name="arrow" /></a>
  ) : (
    <button className="btn-primary" onClick={() => open()}><Icon name="plus" />{content.add}</button>
  )

  return (
    <>
      <PageHeader title={sections[kind]} icon={kind} actions={data && action}>
        {content.description}
      </PageHeader>
      <Failure error={error} />
      {error && <button className="btn-secondary mt-3" onClick={() => { setError(''); void load() }}>Обновить</button>}
      {data && (data[kind].some((row) => !row.catalog_missing) ? <RecordViews kind={kind} data={data} open={open} /> : (
        <EmptyState icon={kind} title={content.empty}>
          {needsProduct ? 'Для записи нужен товар из каталога фермы.' : content.hint}
        </EmptyState>
      ))}
      {!data && !error && <p className="workspace-loading" role="status">Загружаем записи…</p>}
      {editing && (
        <Modal title={editing.remove ? 'Удалить запись' : editing.row ? 'Редактировать запись' : content.add} close={() => setEditing(undefined)} busy={busy}>
          <form onSubmit={submit} className="grid gap-4">
            {editing.remove ? <p className="record-copy">{editing.row?.name && <strong>{editing.row.name}. </strong>}Запись будет удалена из кабинета.</p>
              : <div className="record-form-fields">{fields[kind].map((field) => <RecordField key={field.key} field={field} row={editing.row} products={products} />)}</div>}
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
