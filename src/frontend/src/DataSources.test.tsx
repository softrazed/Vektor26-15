import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, expect, it, vi } from 'vitest'
import { DataSources } from './DataSources'

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
})

it('imports authorized files and keeps the records when the source is disabled', async () => {
  let active = false
  let products = 0
  let job: { id: string, domain: string, status: string, imported: number } | null = null
  const file = new File(['external_id,name\na,Мёд'], 'products.csv')
  const fetch = vi.fn(async (url: string, options: RequestInit) => {
    if (url.endsWith('file-source')) {
      active = true
      return new Response(null, { status: 204 })
    }
    if (url.endsWith('imports/products/csv')) {
      expect(options.body).toBe(file)
      expect(options.headers).toEqual({ 'Content-Type': 'application/octet-stream' })
      products = 1
      job = { id: 'one', domain: 'products', status: 'succeeded', imported: 1 }
      return Response.json(job)
    }
    if (url.endsWith('/sync')) return Response.json(job ? [job] : [])
    if (url.includes('/errors')) return Response.json([])
    if (options.method === 'DELETE') {
      active = false
      return new Response(null, { status: 204 })
    }
    return Response.json({ active, counts: { products, orders: 0 }, last_success_at: null })
  })
  vi.stubGlobal('fetch', fetch)

  render(<DataSources />)
  fireEvent.click(await screen.findByRole('button', { name: 'Включить импорт файлов' }))
  expect(await screen.findByRole('link', { name: 'Скачать шаблон CSV' })).toBeTruthy()
  const input = screen.getByLabelText<HTMLInputElement>('Файл CSV или XLSX')
  fireEvent.change(input, { target: { files: [file] } })
  expect(input.form).toBeTruthy()
  fireEvent.submit(input.form!)
  expect(await screen.findByText('Импорт завершён. Обработано записей — 1.')).toBeTruthy()
  fireEvent.click(screen.getByRole('button', { name: 'Выключить импорт' }))
  expect(await screen.findByText('Импорт выключен. Загруженные данные сохранены.')).toBeTruthy()
  expect(screen.getByRole('button', { name: 'Включить импорт файлов' })).toBeTruthy()
  expect(screen.getByText('1')).toBeTruthy()
})

it('shows the synthetic import and links to recommendations in demo mode', async () => {
  vi.stubGlobal('fetch', vi.fn(async (url: string) => {
    if (url.endsWith('demo-marketplace')) return Response.json({
      status: 'imported', imported_at: '2026-12-16T08:30:00Z',
      summary: { farm_name: 'Демо-ферма', product_count: 3, order_count: 15, sales_count: 7,
        sales_total: '6580', promotion_count: 1 },
    })
    if (url.endsWith('/sync') || url.includes('/errors')) return Response.json([])
    return Response.json({ active: false, counts: { products: 0, orders: 0 }, last_success_at: null })
  }))
  render(<DataSources demo />)
  expect(await screen.findByRole('heading', { name: 'Демо API' })).toBeTruthy()
  expect(screen.getByText('Синтетические данные для демонстрации интеграции.')).toBeTruthy()
  const link = await screen.findByRole('link', { name: 'Посмотреть рекомендации' })
  expect(link.getAttribute('href')).toBe('#today')
  expect(screen.getByText('15')).toBeTruthy()
})
