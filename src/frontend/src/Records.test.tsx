import { cleanup, fireEvent, render, screen, within } from '@testing-library/react'
import { afterEach, expect, it, vi } from 'vitest'
import type { FarmData } from './api'
import { Records } from './Records'

const product = { id: 'honey', name: 'Мёд', description: 'Цветочный мёд', stock: 12, price: 350 }
const data: FarmData = { products: [product], sales: [], promotions: [], segments: [] }

if (!HTMLDialogElement.prototype.showModal) {
  Object.defineProperties(HTMLDialogElement.prototype, {
    showModal: { configurable: true, value(this: HTMLDialogElement) { this.open = true } },
    close: { configurable: true, value(this: HTMLDialogElement) { this.open = false } },
  })
}

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
})

it('saves a sale with a product reference and numeric values, then refreshes the list', async () => {
  const sale = { product_id: product.id, day: '2026-12-15', quantity: 2, revenue: 700.5 }
  let saved: FarmData = data
  const fetch = vi.fn(async (url: string, init?: RequestInit) => {
    if (url === '/api/data' && init?.method === 'GET') return Response.json(saved)
    if (url === '/api/data/sales' && init?.method === 'POST') {
      const record = { id: 'new-sale', ...sale }
      saved = { ...saved, sales: [record] }
      return Response.json(record, { status: 201 })
    }
    throw new Error(`Unexpected request: ${url}`)
  })
  vi.stubGlobal('fetch', fetch)
  render(<Records kind="sales" />)

  fireEvent.click(await screen.findByRole('button', { name: 'Добавить продажу' }))
  const form = within(screen.getByRole('dialog'))
  fireEvent.change(form.getByLabelText('Товар'), { target: { value: sale.product_id } })
  fireEvent.change(form.getByLabelText('Дата'), { target: { value: sale.day } })
  fireEvent.change(form.getByLabelText('Количество, шт.'), { target: { value: '2' } })
  fireEvent.change(form.getByLabelText('Выручка, ₽'), { target: { value: '700.50' } })
  fireEvent.click(form.getByRole('button', { name: 'Сохранить' }))

  const row = await screen.findByRole('article')
  expect(within(row).getByText(product.name)).toBeTruthy()
  expect(screen.queryByRole('dialog')).toBeNull()
  expect(fetch.mock.calls.map(([url, init]) => [url, init?.method])).toEqual([
    ['/api/data', 'GET'], ['/api/data/sales', 'POST'], ['/api/data', 'GET'],
  ])
  expect(JSON.parse(String(fetch.mock.calls[1][1]?.body))).toEqual(sale)
})

it('keeps the product visible when deletion is canceled or rejected by the server', async () => {
  const detail = 'Сначала удалите или перенесите связанные продажи и акции.'
  const fetch = vi.fn(async (url: string, init?: RequestInit) => {
    if (url === '/api/data' && init?.method === 'GET') return Response.json(data)
    if (url === '/api/data/products/honey' && init?.method === 'DELETE') {
      return Response.json({ detail }, { status: 409 })
    }
    throw new Error(`Unexpected request: ${url}`)
  })
  vi.stubGlobal('fetch', fetch)
  render(<Records kind="products" />)

  const remove = await screen.findByRole('button', { name: 'Удалить' })
  fireEvent.click(remove)
  fireEvent.click(within(screen.getByRole('dialog')).getByRole('button', { name: 'Отмена' }))
  expect(screen.queryByRole('dialog')).toBeNull()
  expect(fetch).toHaveBeenCalledTimes(1)

  fireEvent.click(remove)
  const dialog = within(screen.getByRole('dialog'))
  fireEvent.click(dialog.getByRole('button', { name: 'Удалить' }))

  expect((await dialog.findByRole('alert')).textContent).toBe(detail)
  expect(within(screen.getByRole('article')).getByText(product.name)).toBeTruthy()
  expect(fetch.mock.calls.map(([url, init]) => [url, init?.method])).toEqual([
    ['/api/data', 'GET'], ['/api/data/products/honey', 'DELETE'],
  ])
})

it('orders the sales ledger by newest date and totals all recorded sales', async () => {
  vi.stubGlobal('fetch', vi.fn(async () => Response.json({
    ...data,
    sales: [
      { id: 'early', product_id: product.id, day: '2026-12-10', quantity: 2, revenue: 700.5 },
      { id: 'late', product_id: product.id, day: '2026-12-15', quantity: 4, revenue: 1400 },
    ],
  })))
  render(<Records kind="sales" />)

  const rows = await screen.findAllByRole('article')
  expect(rows.map((row) => row.querySelector('time')?.dateTime)).toEqual(['2026-12-15', '2026-12-10'])
  expect(screen.getByText('6 шт.')).toBeTruthy()
  expect(screen.getByText('2 100,5 ₽')).toBeTruthy()
})
