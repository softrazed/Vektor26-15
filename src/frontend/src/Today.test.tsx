import { cleanup, fireEvent, render, screen, within } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import type { Action } from './api'
import { Today } from './Today'

const day = '2026-12-16'
const pending: Action = {
  id: 'urgent-promo',
  kind: 'promotions',
  target_id: 'sample',
  slot: 1,
  title: 'Проверить акцию',
  signal: 'Старт завтра',
  priority: 'Старт скоро',
  effect: 'Готовность зафиксирована',
  change: 'Статус изменится на «Готова».',
  limit: 'Нет данных о приросте продаж',
  input: null,
  score: 95,
  status: 'pending',
}

afterEach(() => {
  cleanup()
  vi.restoreAllMocks()
  vi.unstubAllGlobals()
})

function mockRequests() {
  let confirmed = false
  const fetch = vi.fn(async (_url: string, init?: RequestInit) => {
    if (init?.method === 'POST') {
      confirmed = true
      return Response.json({ status: 'confirmed' })
    }
    const actions = [confirmed ? { ...pending, status: 'confirmed' } : pending]
    return Response.json({ day, actions, has_dismissed: false })
  })
  vi.stubGlobal('fetch', fetch)

  if (!HTMLDialogElement.prototype.showModal) {
    Object.defineProperties(HTMLDialogElement.prototype, {
      showModal: { configurable: true, value(this: HTMLDialogElement) { this.open = true } },
      close: { configurable: true, value(this: HTMLDialogElement) { this.open = false } },
    })
  }
  return fetch
}

describe('Action preview', () => {
  it('cancels without sending a write request', async () => {
    const fetch = mockRequests()
    render(<Today demo />)
    fireEvent.click(await screen.findByRole('button', { name: 'Открыть действие' }))

    const dialog = screen.getByRole('dialog')
    expect(within(dialog).getByText(pending.change)).toBeTruthy()
    fireEvent.click(within(dialog).getByRole('button', { name: 'Закрыть без изменений' }))

    expect(screen.queryByRole('dialog')).toBeNull()
    expect(screen.getByRole('button', { name: 'Открыть действие' })).toBeTruthy()
    expect(fetch.mock.calls.map(([url, init]) => [url, init?.method])).toEqual([['/api/today', 'GET']])
  })

  it('writes only after confirmation and preserves the completed slot', async () => {
    const fetch = mockRequests()
    render(<Today demo />)
    fireEvent.click(await screen.findByRole('button', { name: 'Открыть действие' }))
    const dialog = screen.getByRole('dialog')
    fireEvent.click(within(dialog).getByRole('button', { name: 'Подтвердить' }))

    await screen.findByText('Выполнено')
    const confirmed = screen.getByRole('listitem')
    expect(confirmed.getAttribute('value')).toBe('1')
    expect(within(confirmed).getByText(pending.title)).toBeTruthy()
    expect(screen.queryByRole('button', { name: 'Открыть действие' })).toBeNull()
    expect(fetch).toHaveBeenCalledWith(
      '/api/actions/urgent-promo/confirm',
      expect.objectContaining({ method: 'POST', body: JSON.stringify({ text: '', expected_day: day }) }),
    )
  })
})
