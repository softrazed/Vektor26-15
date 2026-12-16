import { useEffect, useState } from 'react'
import { api, dateLabel, messageOf } from './api'
import type { JournalData, JournalEntry } from './api'
import { Icon } from './icons'
import { EmptyState, Failure, PageHeader } from './ui'

const eventTime = new Intl.DateTimeFormat('ru', { hour: '2-digit', minute: '2-digit', timeZone: 'Europe/Moscow' })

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

  const days = new Map<string, JournalEntry[]>()
  for (const entry of data?.entries ?? []) {
    const date = dateLabel(entry.created_at)
    const entries = days.get(date)
    if (entries) entries.push(entry)
    else days.set(date, [entry])
  }

  return (
    <>
      <PageHeader title="Журнал действий" icon="journal" actions={data?.has_dismissed && (
        <button className="btn-secondary" disabled={restoring || restored} onClick={restore}>Вернуть отклонённые рекомендации</button>
      )}>
        Подтверждённые и отклонённые рекомендации.
      </PageHeader>
      <Failure error={error} />
      {error && <button className="btn-secondary mt-3" onClick={() => { setError(''); void load() }}>Обновить</button>}
      {!data && !error && <p className="workspace-loading" role="status">Загружаем журнал…</p>}
      {restored && (
        <div className="journal-restored">
          <Icon name="check" />
          <p role="status">Отклонённые рекомендации снова доступны для подборки.</p>
          <a className="btn-secondary" href="#today">Открыть «Сегодня» <Icon name="arrow" /></a>
        </div>
      )}
      {data?.entries.length === 0 && (
        <EmptyState icon="journal" title="В журнале пока нет записей" action={<a className="btn-secondary" href="#today">Открыть «Сегодня» <Icon name="arrow" /></a>}>
          Здесь появятся рекомендации, которые вы выполните или отклоните.
        </EmptyState>
      )}
      <div className="journal-timeline">
        {[...days].map(([day, entries]) => (
          <section className="journal-day" key={day}>
            <h2>{day}</h2>
            <ol className="journal-events" role="list">
              {entries.map((entry) => (
                <li className="journal-event" key={entry.entry_id}>
                  <span className="journal-event-icon" data-confirmed={entry.status === 'confirmed' || undefined}>
                    <Icon name={entry.status === 'confirmed' ? 'check' : 'close'} />
                  </span>
                  <div className="journal-event-detail">
                    <div className="journal-event-meta">
                      <span className="workspace-status" data-tone={entry.status === 'confirmed' ? 'positive' : undefined}>
                        {entry.status === 'confirmed' ? 'Выполнено' : 'Отклонено'}
                      </span>
                      {entry.restored_at && <span className="workspace-status" data-tone="positive">Восстановлено</span>}
                      <time dateTime={entry.created_at}>{eventTime.format(new Date(entry.created_at))}</time>
                    </div>
                    <h3>{entry.action.title}</h3>
                    {entry.status === 'confirmed' && <p className="record-copy">{entry.action.change}</p>}
                    {entry.feedback && <p className="record-copy">{entry.feedback}</p>}
                  </div>
                </li>
              ))}
            </ol>
          </section>
        ))}
      </div>
    </>
  )
}
