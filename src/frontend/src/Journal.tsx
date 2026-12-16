import { useEffect, useState } from 'react'
import { api, dateLabel, messageOf } from './api'
import type { JournalData } from './api'
import { Failure, PageHeader } from './ui'

export function Journal() {
  const [data, setData] = useState<JournalData>()
  const [error, setError] = useState('')
  const [restoring, setRestoring] = useState(false)
  const [restored, setRestored] = useState(false)
  const load = () => api<JournalData>('/journal').then(setData).catch((err) => setError(messageOf(err)))
  useEffect(() => { void load() }, [])

  async function restore() {
    if (restoring) return
    setRestoring(true)
    setError('')
    try {
      await api('/journal/restore-dismissed', 'POST')
      setRestored(true)
      await load()
    } catch (err) {
      setError(messageOf(err))
    } finally {
      setRestoring(false)
    }
  }

  return (
    <>
      <PageHeader title="Журнал действий">
        Подтверждённые и отклонённые рекомендации.
      </PageHeader>
      <Failure error={error} />
      {error && <button className="btn-secondary mt-3" onClick={() => { setError(''); void load() }}>Обновить</button>}
      {!data && !error && <p>Загружаем журнал…</p>}
      {data?.has_dismissed && (
        <button className="btn-secondary mb-4" disabled={restoring || restored} onClick={restore}>Вернуть отклонённые рекомендации</button>
      )}
      {restored && (
        <div className="mb-4 flex flex-wrap items-center gap-3">
          <p className="text-sm text-green-800" role="status">Отклонённые рекомендации снова доступны для подборки.</p>
          <a className="btn-primary" href="#today">Открыть «Сегодня»</a>
        </div>
      )}
      {data?.entries.length === 0 && <p className="panel text-sm text-stone-600">В журнале пока нет записей.</p>}
      <ol className="grid gap-3">
        {data?.entries.map((entry) => (
          <li className="panel" key={entry.entry_id}>
            <p className="text-sm text-stone-600">
              {dateLabel(entry.created_at)} · {entry.status === 'confirmed' ? 'Выполнено' : 'Отклонено'}
              {entry.restored_at && ' · Восстановлено'}
            </p>
            <h2 className="mt-1 font-semibold">{entry.action.title}</h2>
            {entry.status === 'confirmed' && <p className="mt-1 text-sm text-stone-600">{entry.action.change}</p>}
            {entry.feedback && <p className="mt-1 whitespace-pre-wrap break-words text-sm text-stone-600">{entry.feedback}</p>}
          </li>
        ))}
      </ol>
    </>
  )
}
