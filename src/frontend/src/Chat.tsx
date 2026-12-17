import { useEffect, useRef, useState } from 'react'
import type { FormEvent } from 'react'
import { api, messageOf } from './api'
import type { Action, JournalData, Message, TodayData } from './api'
import { Icon } from './icons'
import { Failure, PageHeader } from './ui'

const starterQuestions = ['Почему эти действия в приоритете?', 'Каких данных не хватает для рекомендаций?']
const actionQuestions = ['Почему это действие важно сейчас?', 'Что изменится после подтверждения?']

export function Chat({ actionId }: { actionId: string | null }) {
  const [messages, setMessages] = useState<Message[]>([])
  const [context, setContext] = useState({ today: [] as Action[], actions: new Map<string, Action>() })
  const [text, setText] = useState('')
  const [pending, setPending] = useState('')
  const [error, setError] = useState('')
  const [loading, setLoading] = useState(true)
  const historyRegion = useRef<HTMLDivElement>(null)
  const composer = useRef<HTMLTextAreaElement>(null)
  const sendButton = useRef<HTMLButtonElement>(null)

  function load() {
    setLoading(true)
    setError('')
    Promise.all([api<Message[]>('/chat'), api<TodayData>('/today'), api<JournalData>('/journal')])
      .then(([history, today, journal]) => {
        setMessages(history)
        const all = new Map(journal.entries.map((entry) => [entry.action_id, entry.action]))
        today.actions.forEach((action) => all.set(action.id, action))
        setContext({ today: today.actions, actions: all })
      })
      .catch((err) => setError(messageOf(err)))
      .finally(() => setLoading(false))
  }

  useEffect(load, [])
  useEffect(() => {
    const region = historyRegion.current
    if (region && (pending || messages.length > 0)) region.scrollTop = region.scrollHeight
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

  const selected = actionId ? context.actions.get(actionId) : undefined

  return (
    <>
      <PageHeader title="Чат с Пэтриком" icon="chat">
        Спросите Пэтрика, почему действие попало в подборку и что изменится после подтверждения.
      </PageHeader>
      <div className="chat-workspace">
        <section className="chat-thread" aria-label="Переписка с Пэтриком">
          {actionId && (
            <div className="chat-context">
              <Icon name="promotions" />
              <p>{selected?.title ?? 'Вопрос о выбранном действии'}</p>
              <a className="btn-quiet" href="#chat">Очистить контекст</a>
            </div>
          )}
          <div className="chat-history" ref={historyRegion} aria-busy={loading}>
            {loading ? <p className="workspace-loading" role="status">Загружаем историю…</p>
              : messages.length === 0 && !pending && (
                <div className="chat-welcome">
                  <img src="/cabbage-mark.webp" alt="" width="56" height="56" />
                  <h2>С чего начнём?</h2>
                  <div className="chat-starters">
                    {(actionId ? actionQuestions : starterQuestions).map((question) => (
                      <button key={question} type="button" className="btn-secondary" onClick={() => {
                        setText(question)
                        composer.current?.focus()
                        if (window.matchMedia?.('(max-width: 61.99rem)').matches) {
                          requestAnimationFrame(() => sendButton.current?.scrollIntoView?.({ block: 'nearest' }))
                        }
                      }}>
                        {question}<Icon name="arrow" />
                      </button>
                    ))}
                  </div>
                </div>
              )}
            <ol className="chat-messages" role="list" aria-live="polite" aria-label="Сообщения">
              {messages.map((entry) => (
                <li key={entry.id} className="chat-message" data-role={entry.role}>
                  <p>{entry.role === 'user' ? 'Вы' : 'Пэтрик'}</p>
                  <div>{entry.content}</div>
                </li>
              ))}
              {pending && (
                <>
                  <li className="chat-message" data-role="user"><p>Вы</p><div>{pending}</div></li>
                  <li className="chat-pending" role="status">Пэтрик готовит ответ…</li>
                </>
              )}
            </ol>
          </div>
          <form className="chat-composer" onSubmit={send}>
            <label>
              Ваш вопрос
              <textarea ref={composer} maxLength={2000} value={text} onChange={(event) => setText(event.target.value)} rows={2}
                placeholder="Напишите сообщение…" disabled={Boolean(pending)} required />
            </label>
            <Failure error={error} />
            <div className="chat-composer-footer">
              <p>Вопрос и сведения о рекомендациях передаются Пэтрику через RouterAI.</p>
              <div className="chat-composer-actions">
                {error && <button className="btn-secondary" type="button" onClick={load} disabled={Boolean(pending)}>Обновить историю</button>}
                <button ref={sendButton} className="btn-primary" disabled={loading || Boolean(pending) || !text.trim()}>Отправить <Icon name="send" /></button>
              </div>
            </div>
          </form>
        </section>
        <aside className="chat-recommendations" aria-label="Рекомендации на сегодня">
          <h2>Рекомендации на сегодня</h2>
          {context.today.map((action) => (
            <a key={action.id} href={'#chat?action=' + action.id} aria-current={action.id === actionId ? 'true' : undefined}>
              <span>{action.title}</span><Icon name="arrow" />
            </a>
          ))}
          <a className="chat-today-link" href="#today">Открыть «Сегодня» <Icon name="arrow" /></a>
        </aside>
      </div>
    </>
  )
}
