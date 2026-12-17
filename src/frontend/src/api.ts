export interface Account {
  id: string
  email: string
  farm_name: string
  demo: boolean
}

export const sections = {
  products: 'Товары',
  sales: 'Продажи',
  promotions: 'Акции',
  segments: 'Покупатели',
} as const

export type Kind = keyof typeof sections
export type FieldValue = string | number | boolean | null | undefined
export type FarmRecord = { id: string } & Record<string, FieldValue>
export type FarmData = Record<Kind, FarmRecord[]>

export interface Action {
  id: string
  rule?: string
  kind: Kind
  target_id: string
  title: string
  signal: string
  priority: string
  effect: string
  limit: string | null
  change: string
  input: 'description' | 'note' | 'sale' | null
  score: number
  slot: number
  status: 'pending' | 'confirmed'
  summary?: {
    name: string
    metric: { kind: 'starts_on'; value: string } | { kind: 'sales_change' | 'stock'; value: number } | null
  }
}

export interface TodayData {
  day: string
  demo_import_pending?: boolean
  has_catalog?: boolean
  actions: Action[]
  has_dismissed: boolean
}

export interface JournalEntry {
  entry_id: number
  action_id: string
  action: Action
  status: 'confirmed' | 'dismissed'
  feedback: string
  created_at: string
  restored_at: string | null
  before_state?: Record<string, FieldValue> | null
  after_state?: Record<string, FieldValue> | null
}

export interface JournalData {
  entries: JournalEntry[]
  has_dismissed: boolean
}

export interface Message {
  id: number
  role: 'user' | 'assistant'
  content: string
  action_id: string | null
}

export class ApiError extends Error {
  constructor(public status: number, message: string) {
    super(message)
  }
}

export async function api<T>(url: string, method = 'GET', body?: unknown): Promise<T> {
  const binary = body instanceof Blob
  const response = await fetch('/api' + url, {
    method,
    headers: body === undefined ? undefined : { 'Content-Type': binary ? 'application/octet-stream' : 'application/json' },
    body: binary ? body : body === undefined ? undefined : JSON.stringify(body),
  })
  if (response.status === 204) return undefined as T
  const result = await response.json().catch(() => null)
  if (!response.ok) {
    throw new ApiError(
      response.status,
      typeof result?.detail === 'string' ? result.detail : 'Не удалось выполнить запрос.',
    )
  }
  if (result === null) throw new Error('Сервер вернул пустой ответ.')
  return result as T
}

export function messageOf(error: unknown): string {
  if (error instanceof ApiError) return error.message
  return 'Не удалось связаться с сервером. Попробуйте ещё раз.'
}

export function dateLabel(iso: string): string {
  return new Intl.DateTimeFormat('ru', {
    day: 'numeric',
    month: 'long',
    year: 'numeric',
    timeZone: 'Europe/Moscow',
  }).format(new Date(iso))
}
