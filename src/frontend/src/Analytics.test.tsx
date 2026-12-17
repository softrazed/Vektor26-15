import { cleanup, fireEvent, render, screen, within } from '@testing-library/react'
import { afterEach, expect, it, vi } from 'vitest'
import { Analytics } from './Analytics'

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
})

it('shows imported figures and distinguishes zero views from missing data on the chart', async () => {
  vi.stubGlobal('fetch', vi.fn(async () => Response.json({
    source: 'marketplace',
    synthetic: false,
    start: '2026-12-01',
    end: '2026-12-03',
    summary: { orders: 1, revenue: 600, units: 2, views: 10, average_order: 600 },
    coverage: null,
    previous: null,
    order_gaps: 0,
    product_series: null,
    view_days: 2,
    series: [
      { day: '2026-12-01', orders: 1, revenue: 600, units: 2, views: 10 },
      { day: '2026-12-02', orders: null, revenue: null, units: null, views: null },
      { day: '2026-12-03', orders: null, revenue: null, units: null, views: 0 },
    ],
    products: [{
      id: 'market-abc', name: 'Мёд', revenue: 600, units: 2, revenue_incomplete: false,
      views: 10, view_days: 2, stock: 4, unit_cost: null, unit_contribution: null,
      stock_threshold: null, orders_per_100_views: null,
    }],
  })))
  render(<Analytics productId={null} />)
  await screen.findByRole('heading', { name: 'Динамика' })
  fireEvent.change(screen.getByLabelText('Показатель'), { target: { value: 'views' } })

  expect(screen.getByRole('img', { name: /Просмотры по дням/ })).toBeTruthy()
  const details = screen.getByText('Значения по дням').closest('details')!
  const rows = within(details).getAllByRole('row', { hidden: true })
  expect(rows[2].lastElementChild?.textContent).toBe('—')
  expect(rows[3].lastElementChild?.textContent).toBe('0')
  expect(screen.getByRole('button', { name: 'Мёд' })).toBeTruthy()
})
