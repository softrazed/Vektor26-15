import { cleanup, fireEvent, render, screen, within } from '@testing-library/react'
import { afterEach, expect, it, vi } from 'vitest'
import type { Action, JournalData, Message, TodayData } from './api'
import { Chat } from './Chat'

const action: Action = {
  id: 'promo',
  kind: 'promotions',
  target_id: 'sample',
  title: 'Проверить акцию',
  signal: 'Старт завтра',
  priority: 'Старт скоро',
  effect: 'Готовность зафиксирована',
  change: 'Статус изменится на «Готова».',
  limit: 'Нет данных о приросте продаж',
  input: null,
  score: 95,
  slot: 1,
  status: 'pending',
}

const day = '2026-12-16'
const today: TodayData = { day, actions: [], has_dismissed: true }
const journal: JournalData = {
  entries: [{
    entry_id: 1,
    action_id: action.id,
    action,
    status: 'dismissed',
    feedback: 'Переносим запуск',
    created_at: `${day}T08:00:00Z`,
    restored_at: null,
  }],
  has_dismissed: true,
}

if (!Element.prototype.scrollIntoView) {
  Object.defineProperty(Element.prototype, 'scrollIntoView', { configurable: true, value: () => {} })
}

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
})

it('keeps the draft after a failed reply and retries with the journal action as context', async () => {
  const question = 'Почему акция первая?'
  const reply = 'До старта остался один день.'
  const messages: Message[] = [
    { id: 1, role: 'user', content: question, action_id: action.id },
    { id: 2, role: 'assistant', content: reply, action_id: action.id },
  ]
  let attempts = 0
  const fetch = vi.fn(async (url: string, init?: RequestInit) => {
    if (url === '/api/today') return Response.json(today)
    if (url === '/api/journal') return Response.json(journal)
    if (url !== '/api/chat') throw new Error(`Unexpected request: ${url}`)
    if (init?.method === 'GET') return Response.json([])
    attempts += 1
    return attempts === 1
      ? Response.json({ detail: 'Попробуйте ещё раз.' }, { status: 502 })
      : Response.json(messages)
  })
  vi.stubGlobal('fetch', fetch)
  render(<Chat actionId={action.id} />)

  await screen.findByText(action.title)
  expect(screen.getByRole('link', { name: 'Очистить контекст' }).getAttribute('href')).toBe('#chat')
  const draft = screen.getByRole<HTMLTextAreaElement>('textbox', { name: 'Ваш вопрос' })
  const send = screen.getByRole<HTMLButtonElement>('button', { name: 'Отправить' })
  expect(send.disabled).toBe(true)
  fireEvent.click(screen.getByRole('button', { name: 'Что изменится после подтверждения?' }))
  expect(draft.value).toBe('Что изменится после подтверждения?')
  expect(attempts).toBe(0)
  fireEvent.change(draft, { target: { value: ` ${question} ` } })
  fireEvent.click(send)

  expect((await screen.findByRole('alert')).textContent).toBe('Попробуйте ещё раз.')
  expect(draft.value).toBe(` ${question} `)
  expect(within(screen.getByRole('list')).queryAllByRole('listitem')).toEqual([])
  fireEvent.click(send)

  await screen.findByText(reply)
  expect(draft.value).toBe('')
  expect(screen.queryByRole('alert')).toBeNull()
  expect(within(screen.getByRole('list')).getAllByRole('listitem')).toHaveLength(2)
  expect(fetch.mock.calls.filter(([, init]) => init?.method === 'POST').map(([url, init]) => ({
    url,
    body: JSON.parse(String(init?.body)),
  }))).toEqual([
    { url: '/api/chat', body: { text: question, action_id: action.id } },
    { url: '/api/chat', body: { text: question, action_id: action.id } },
  ])
})
