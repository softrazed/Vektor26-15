import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, expect, it, vi } from 'vitest'
import { Journal } from './Journal'

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
})

it('restores recommendations from the journal and links back to Today', async () => {
  let restored = false
  const fetch = vi.fn(async (url: string) => {
    if (url.endsWith('restore-dismissed')) {
      restored = true
      return Response.json({ restored: 1 })
    }
    return Response.json({
      has_dismissed: !restored,
      entries: [{
        entry_id: 1,
        action_id: 'promo',
        action: { title: 'Проверить акцию' },
        status: 'dismissed',
        created_at: '2026-12-16T13:00:00Z',
        restored_at: restored ? '2026-12-16T14:00:00Z' : null,
        feedback: '',
      }],
    })
  })
  vi.stubGlobal('fetch', fetch)

  render(<Journal />)
  fireEvent.click(await screen.findByRole('button', { name: 'Вернуть отклонённые рекомендации' }))
  expect(await screen.findByText(/Восстановлено/)).toBeTruthy()
  expect(screen.getByText('Проверить акцию')).toBeTruthy()
  expect(screen.getByRole('link', { name: 'Открыть «Сегодня»' }).getAttribute('href')).toBe('#today')
  expect(fetch).toHaveBeenCalledWith(
    '/api/journal/restore-dismissed',
    expect.objectContaining({ method: 'POST' }),
  )
})
