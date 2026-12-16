import { useEffect, useRef, useState } from 'react'
import type { FormEvent } from 'react'
import { api, messageOf } from './api'
import type { Action, JournalData, Message, TodayData } from './api'
import { Failure, PageHeader } from './ui'

export function Chat({ actionId }: { actionId: string | null }) {
  const [messages, setMessages] = useState<Message[]>([])
  const [actions, setActions] = useState<Action[]>([])
  const [text, setText] = useState('')
  const [pending, setPending] = useState('')
  const [error, setError] = useState('')
  const [loading, setLoading] = useState(true)
  const bottom = useRef<HTMLDivElement>(null)

  function load() {
    setLoading(true)
    setError('')
    Promise.all([api<Message[]>('/chat'), api<TodayData>('/today'), api<JournalData>('/journal')])
      .then(([history, today, journal]) => {
        setMessages(history)
        const all = new Map(journal.entries.map((entry) => [entry.action_id, entry.action]))
        today.actions.forEach((action) => all.set(action.id, action))
        setActions([...all.values()])
      })
      .catch((err) => setError(messageOf(err)))
      .finally(() => setLoading(false))
  }

  useEffect(load, [])
  useEffect(() => {
    if (pending || messages.length > 0) bottom.current?.scrollIntoView({ block: 'nearest' })
  }, [messages, pending])

  async function send(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const question = text.trim()
    if (!question || pending || loading) return
    setPending(question)
    setError('')
    try {
      setMessages(await api<Message[]>('/chat', 'POST', { text: question, action_id: actionId }))
      setText('')
    } catch (err) {
      setError(messageOf(err))
    } finally {
      setPending('')
    }
  }

  const selected = actions.find((action) => action.id === actionId)

  return (
    <>
      <PageHeader title="Чат с помощником">
        Спросите Luna, почему действие попало в подборку и что изменится после подтверждения.
      </PageHeader>
      {actionId && (
        <div className="mb-4 flex flex-wrap items-center gap-2 rounded-lg bg-green-50 p-3 text-sm text-green-950">
          <span className="mr-auto">{selected?.title ?? 'Вопрос о выбранном действии'}</span>
          <a className="btn-secondary" href="#chat">Очистить контекст</a>
        </div>
      )}
      <div className="panel mb-4 max-h-[50dvh] min-h-44 overflow-y-auto" aria-busy={loading}>
        {loading ? <p className="text-sm text-stone-600">Загружаем историю…</p>
          : messages.length === 0 && !pending && <p className="text-sm text-stone-600">В этой переписке пока нет сообщений.</p>}
        <ol className="space-y-3" aria-live="polite">
          {messages.map((entry) => (
            <li key={entry.id} className={entry.role === 'user' ? 'ml-auto w-fit max-w-[90%] rounded-lg bg-green-50 p-3' : 'mr-auto w-fit max-w-[95%] rounded-lg bg-stone-100 p-3'}>
              <p className="mb-1 text-xs font-semibold">{entry.role === 'user' ? 'Вы' : 'Luna'}</p>
              <p className="whitespace-pre-wrap break-words text-sm">{entry.content}</p>
            </li>
          ))}
          {pending && (
            <>
              <li className="ml-auto w-fit max-w-[90%] rounded-lg bg-green-50 p-3">
                <p className="mb-1 text-xs font-semibold">Вы</p>
                <p className="whitespace-pre-wrap break-words text-sm">{pending}</p>
              </li>
              <li className="text-sm text-stone-600">Luna готовит ответ…</li>
            </>
          )}
        </ol>
        <div ref={bottom} />
      </div>
      <form className="grid gap-3" onSubmit={send}>
        <label>
          Ваш вопрос
          <textarea maxLength={2000} value={text} onChange={(event) => setText(event.target.value)} rows={3} disabled={Boolean(pending)} required />
        </label>
        <p className="text-xs text-stone-600">Для ответа вопрос и сведения о рекомендациях передаются в Luna через RouterAI.</p>
        <Failure error={error} />
        <div className="flex flex-wrap gap-2">
          <button className="btn-primary" disabled={loading || Boolean(pending) || !text.trim()}>Отправить</button>
          {error && <button className="btn-secondary" type="button" onClick={load} disabled={Boolean(pending)}>Обновить историю</button>}
        </div>
      </form>
    </>
  )
}
