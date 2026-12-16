import { useEffect, useState } from 'react'
import type { FormEvent } from 'react'
import { api, dateLabel, messageOf } from './api'
import type { Action, TodayData } from './api'
import { Failure, Modal, PageHeader } from './ui'

export function Today({ demo }: { demo: boolean }) {
  const [data, setData] = useState<TodayData>()
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')
  const [editing, setEditing] = useState<{ action: Action; dismiss: boolean; day: string }>()
  const [busy, setBusy] = useState(false)
  const [dialogError, setDialogError] = useState('')

  const load = () => api<TodayData>('/today').then(setData).catch((err) => setError(messageOf(err)))
  useEffect(() => { void load() }, [])
  useEffect(() => {
    if (!data?.demo_import_pending) return
    const timer = window.setTimeout(() => { void load() }, 1000)
    return () => window.clearTimeout(timer)
  }, [data])

  function open(action: Action, dismiss: boolean) {
    if (!data) return
    setDialogError('')
    setEditing({ action, dismiss, day: data.day })
  }

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (!editing || busy) return
    const form = new FormData(event.currentTarget)
    const { action, dismiss } = editing
    const body = action.input === 'sale' && !dismiss
      ? { quantity: Number(form.get('quantity')), revenue: Number(form.get('revenue')) }
      : { text: String(form.get('text') || '') }
    setBusy(true)
    setDialogError('')
    setError('')
    try {
      await api('/actions/' + action.id + (dismiss ? '/dismiss' : '/confirm'), 'POST',
        dismiss ? body : { ...body, expected_day: editing.day })
      setEditing(undefined)
      setNotice(dismiss ? 'Рекомендация скрыта.' : 'Действие выполнено и сохранено в журнале.')
      await load()
    } catch (err) {
      setDialogError(messageOf(err))
      await load()
    } finally {
      setBusy(false)
    }
  }

  return (
    <>
      <PageHeader title="Действия на сегодня">
        {data && dateLabel(data.day)}
      </PageHeader>
      {demo && <p className="mb-5 rounded-lg bg-amber-50 px-4 py-3 text-sm text-amber-900">Здесь используются синтетические данные для демонстрации.</p>}
      <Failure error={error} />
      {error && <button className="btn-secondary mt-3" onClick={() => { setError(''); void load() }}>Обновить</button>}
      {notice && <p className="mb-4 text-sm text-green-800" role="status">{notice}</p>}
      {!data && !error && <p>Загружаем рекомендации…</p>}
      {data?.demo_import_pending && <p className="panel text-sm text-stone-600" role="status">Загружаем данные из демо API…</p>}
      {data && !data.demo_import_pending && data.actions.length === 0 && (
        <div className="panel text-sm text-stone-600">
          {data.has_dismissed ? (
            <>
              <p>Сейчас нет действий. Отклонённые рекомендации можно вернуть из журнала.</p>
              <a className="btn-primary mt-4" href="#journal">Открыть журнал</a>
            </>
          ) : (
            <>
              <p>Пока нет действий. Добавьте товары и записи о продажах или запланируйте акцию.</p>
              <a className="btn-primary mt-4" href="#products">Открыть товары</a>
            </>
          )}
        </div>
      )}
      <ol className="grid gap-4">
        {data?.actions.map((action) => (
          <li key={action.id} value={action.slot} className="panel">
            <div className="flex items-start gap-3">
              <span className="grid size-8 shrink-0 place-items-center rounded-lg bg-green-50 font-semibold text-green-900" aria-label={'Приоритет ' + action.slot}>
                {action.slot}
              </span>
              <div>
                <h2 className="text-lg font-semibold leading-7">{action.title}</h2>
                {action.status === 'confirmed' && <p className="text-sm font-medium text-green-800">Выполнено</p>}
              </div>
            </div>
            <dl className="mt-4 grid gap-3 text-sm sm:grid-cols-2">
              <div><dt className="font-semibold">Сигнал</dt><dd className="mt-1 text-stone-600">{action.signal}</dd></div>
              <div><dt className="font-semibold">Почему сейчас</dt><dd className="mt-1 text-stone-600">{action.priority}</dd></div>
              <div><dt className="font-semibold">Ожидаемый эффект</dt><dd className="mt-1 text-stone-600">{action.effect}</dd></div>
              {action.limit && <div><dt className="font-semibold">Ограничения данных</dt><dd className="mt-1 text-stone-600">{action.limit}</dd></div>}
            </dl>
            <div className="mt-5 flex flex-wrap gap-2">
              {action.status === 'pending' && <button className="btn-primary" onClick={() => open(action, false)}>Открыть действие</button>}
              <a className="btn-secondary" href={'#chat?action=' + action.id}>Спросить в чате</a>
              {action.status === 'pending' && <button className="btn-quiet" onClick={() => open(action, true)}>Скрыть рекомендацию</button>}
            </div>
          </li>
        ))}
      </ol>
      {editing && (
        <Modal title={editing.dismiss ? 'Отклонить рекомендацию' : 'Подтвердить действие'} close={() => setEditing(undefined)} busy={busy}>
          <form onSubmit={submit} className="grid gap-4">
            <div>
              <p className="font-medium">{editing.action.title}</p>
              <p className="mt-1 text-sm text-stone-600">
                {editing.dismiss ? 'Рекомендация исчезнет из подборки. Её можно вернуть из журнала.' : editing.action.change}
              </p>
            </div>
            {!editing.dismiss && editing.action.input === 'sale' ? (
              <>
                <label>Количество, шт.<input name="quantity" type="number" min="1" max="1000000000" required /></label>
                <label>Выручка, ₽<input name="revenue" type="number" min="0" max="1000000000" step="0.01" required /></label>
              </>
            ) : (editing.dismiss || editing.action.input) && (
              <label>
                {editing.dismiss ? 'Причина (необязательно)' : editing.action.input === 'description' ? 'Описание товара' : 'Заметка'}
                <textarea name="text" rows={4} maxLength={1500} required={!editing.dismiss} />
              </label>
            )}
            <Failure error={dialogError} />
            <div className="flex flex-wrap gap-2">
              <button className="btn-primary" disabled={busy}>{editing.dismiss ? 'Скрыть' : 'Подтвердить'}</button>
              <button type="button" className="btn-secondary" disabled={busy} onClick={() => setEditing(undefined)}>Закрыть без изменений</button>
            </div>
          </form>
        </Modal>
      )}
    </>
  )
}
