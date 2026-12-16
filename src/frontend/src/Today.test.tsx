import { cleanup, fireEvent, render, screen, within } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { dateLabel } from './api'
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

if (!HTMLDialogElement.prototype.showModal) {
  Object.defineProperties(HTMLDialogElement.prototype, {
    showModal: { configurable: true, value(this: HTMLDialogElement) { this.open = true } },
    close: { configurable: true, value(this: HTMLDialogElement) { this.open = false } },
  })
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

  it('reloads after a stale sales confirmation and uses the new day when the action is reopened', async () => {
    const action: Action = {
      ...pending,
      id: 'sparse-sales',
      kind: 'products',
      title: 'Дополнить продажи',
      signal: 'Продажи внесены за один день',
      priority: 'Нужно минимум три дня с записями',
      effect: 'В учёте появится ещё одна продажа',
      change: 'Будет сохранена продажа за вчера.',
      limit: 'Данных пока недостаточно для прогноза',
      input: 'sale',
      score: 35,
    }
    const nextDay = '2026-12-17'
    const stale = 'Начался новый день. Откройте актуальную рекомендацию.'
    let currentDay = day
    let confirmed = false
    const fetch = vi.fn(async (url: string, init?: RequestInit) => {
      if (url === '/api/today' && init?.method === 'GET') {
        return Response.json({
          day: currentDay,
          actions: [{ ...action, status: confirmed ? 'confirmed' : 'pending' }],
          has_dismissed: false,
        })
      }
      if (url === '/api/actions/sparse-sales/confirm' && init?.method === 'POST') {
        if (currentDay === day) {
          currentDay = nextDay
          return Response.json({ detail: stale }, { status: 409 })
        }
        confirmed = true
        return Response.json({ status: 'confirmed' })
      }
      throw new Error(`Unexpected request: ${url}`)
    })
    vi.stubGlobal('fetch', fetch)
    render(<Today demo />)

    function submitSale() {
      fireEvent.click(screen.getByRole('button', { name: /Добавить продажу/ }))
      const dialog = within(screen.getByRole('dialog'))
      expect(dialog.getByText('Данных пока недостаточно для прогноза')).toBeTruthy()
      fireEvent.change(dialog.getByLabelText('Количество, шт.'), { target: { value: '2' } })
      fireEvent.change(dialog.getByLabelText('Выручка, ₽'), { target: { value: '0' } })
      fireEvent.click(dialog.getByRole('button', { name: 'Подтвердить' }))
    }

    await screen.findByRole('button', { name: /Добавить продажу/ })
    submitSale()
    expect((await screen.findByRole('alert')).textContent).toBe(stale)
    await screen.findByLabelText(dateLabel(nextDay))
    expect(screen.queryByText('Выполнено')).toBeNull()
    fireEvent.click(screen.getByRole('button', { name: 'Закрыть без изменений' }))

    submitSale()
    await screen.findByText('Выполнено')

    expect(fetch.mock.calls.filter(([, init]) => init?.method === 'POST').map(([, init]) =>
      JSON.parse(String(init?.body)),
    )).toEqual([
      { quantity: 2, revenue: 0, expected_day: day },
      { quantity: 2, revenue: 0, expected_day: nextDay },
    ])
  })
})
