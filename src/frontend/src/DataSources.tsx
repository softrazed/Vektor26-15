import { useEffect, useState } from 'react'
import type { FormEvent } from 'react'
import { api, ApiError, messageOf } from './api'
import { Icon } from './icons'
import { Failure, PageHeader } from './ui'

const source = '/integrations/svoe-rodnoe'
const domains = { products: 'Товары', orders: 'Заказы', views: 'Просмотры товаров' } as const
type Domain = keyof typeof domains

interface SourceStatus {
  active: boolean
  last_success_at: string | null
  counts: Record<Domain, number>
  view_rows?: number
}

interface Job {
  id: string
  domain: Domain | 'all'
  status: 'running' | 'succeeded' | 'failed'
  started_at: string
  imported: number | null
  error_message: string | null
}

const timeLabel = (iso: string) => new Intl.DateTimeFormat('ru', {
  dateStyle: 'medium', timeStyle: 'short', timeZone: 'Europe/Moscow',
}).format(new Date(iso))

async function getSource() {
  const [status, jobs, errors] = await Promise.all([
    api<SourceStatus>(source), api<Job[]>(`${source}/sync`), api<Job[]>(`${source}/errors?limit=5`),
  ])
  return { status, latest: jobs[0], errors }
}

type DemoSourceStatus = { status: 'pending' | 'retrying' | 'unavailable' } | {
  status: 'imported'
  imported_at: string
  summary: {
    farm_name: string
    product_count: number
    order_count: number
    sales_count: number
    sales_total: string
    promotion_count: number
  }
}

function DemoSource() {
  const [data, setData] = useState<DemoSourceStatus>()
  const [error, setError] = useState('')
  useEffect(() => {
    let mounted = true
    let timer: number | undefined
    async function refresh() {
      try {
        const result = await api<DemoSourceStatus>('/demo-marketplace')
        if (!mounted) return
        setData(result)
        setError('')
        if (result.status === 'pending' || result.status === 'retrying') {
          timer = window.setTimeout(() => void refresh(), 1500)
        }
      } catch (err) {
        if (mounted) setError(messageOf(err))
      }
    }
    void refresh()
    return () => { mounted = false; window.clearTimeout(timer) }
  }, [])

  return (
    <section className="demo-source" aria-labelledby="demo-api-title">
      <div className="source-title">
        <span className="workspace-icon"><Icon name="sources" /></span>
        <div><h2 id="demo-api-title">Демо API</h2><p>Синтетические данные для демонстрации интеграции.</p></div>
      </div>
      <Failure error={error} />
      {data?.status === 'imported' ? (
        <>
          <p className="record-copy">{data.summary.farm_name} · Импортировано {timeLabel(data.imported_at)}</p>
          <dl className="demo-facts">
            <div><dt>Товары</dt><dd>{data.summary.product_count}</dd></div>
            <div><dt>Заказы</dt><dd>{data.summary.order_count}</dd></div>
            <div><dt>Завершённые оплаченные заказы</dt><dd>{data.summary.sales_count}</dd></div>
            <div><dt>Выручка по этим заказам</dt><dd>{new Intl.NumberFormat('ru', { style: 'currency', currency: 'RUB' }).format(Number(data.summary.sales_total))}</dd></div>
            <div><dt>Акции</dt><dd>{data.summary.promotion_count}</dd></div>
          </dl>
          <a className="btn-secondary" href="#today">Посмотреть рекомендации <Icon name="arrow" /></a>
        </>
      ) : !error && (
        <p className="text-sm text-stone-600" role="status">
          {data?.status === 'retrying' ? 'Демо API временно недоступен. Повторяем загрузку.'
            : data?.status === 'unavailable' ? 'Для этого аккаунта импорт через демо API недоступен.'
            : 'Загружаем данные демо-фермы…'}
        </p>
      )}
    </section>
  )
}

export function DataSources({ demo = false }: { demo?: boolean }) {
  const [data, setData] = useState<Awaited<ReturnType<typeof getSource>>>()
  const [domain, setDomain] = useState<Domain>('products')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')

  const running = data?.latest?.status === 'running'
  useEffect(() => {
    let mounted = true
    function update() {
      getSource().then((result) => { if (mounted) setData(result) })
        .catch((err) => { if (mounted) setError(messageOf(err)) })
    }
    update()
    const timer = running ? window.setInterval(update, 2500) : undefined
    return () => { mounted = false; window.clearInterval(timer) }
  }, [running])

  async function act(operation: () => Promise<void>) {
    setBusy(true)
    setError('')
    setNotice('')
    try {
      await operation()
    } catch (err) {
      setError(messageOf(err))
    } finally {
      try {
        setData(await getSource())
      } catch (err) {
        setError((current) => current || messageOf(err))
      } finally {
        setBusy(false)
      }
    }
  }

  function upload(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const form = event.currentTarget
    const input = form.elements.namedItem('file')
    const file = input instanceof HTMLInputElement ? input.files?.[0] : undefined
    if (!file?.size) return
    const format = file.name.split('.').at(-1)?.toLowerCase()
    if (format !== 'csv' && format !== 'xlsx') {
      setError('Выберите файл CSV или XLSX.')
      return
    }
    void act(async () => {
      if (file.size > 5 * 1024 * 1024) throw new ApiError(413, 'Размер файла должен быть до 5 МБ.')
      const job = await api<Job>(`${source}/imports/${domain}/${format}`, 'POST', file)
      setNotice(`Импорт завершён. Обработано записей — ${job.imported ?? 0}.`)
      form.reset()
    })
  }

  return (
    <>
      <PageHeader title="Источники данных" icon="sources">
        Загружайте товары, заказы и просмотры карточек для аналитики и рекомендаций.
      </PageHeader>
      <section className="import-workspace" aria-labelledby="rodnoe-title">
        <div className="source-title">
          <span className="workspace-icon"><Icon name="farm" /></span>
          <div>
            <h2 id="rodnoe-title">Своё Родное</h2>
            <p>Для прямого подключения требуется доступ к API от Россельхозбанка. Сейчас доступны файлы CSV и XLSX.</p>
          </div>
        </div>
        {data ? (
          <>
            <div className="import-columns">
              <div className="import-main">
                <h3>Загрузка файлов</h3>
                {data.status.active ? (
                  <form onSubmit={upload} className="import-form">
                    <label>Тип данных
                      <select value={domain} disabled={busy || running} onChange={(event) => setDomain(event.target.value as Domain)}>
                        {Object.entries(domains).map(([id, label]) => <option key={id} value={id}>{label}</option>)}
                      </select>
                    </label>
                    <a className="import-template" href={`/api${source}/imports/templates/${domain}`} download><Icon name="download" />Скачать шаблон CSV</a>
                    <div className="import-file">
                      <label>Файл CSV или XLSX<input name="file" type="file" accept=".csv,.xlsx" required disabled={busy || running} /></label>
                      <p>До 5 МБ, 10 000 строк. Уберите контакты покупателей.</p>
                    </div>
                    <details className="import-instructions">
                      <summary className="cursor-pointer font-medium">Как заполнить шаблон</summary>
                      <p className="mt-2">Сохраните идентификаторы текстом, чтобы сохранить начальные нули. Цены указывайте в рублях с точкой в качестве десятичного разделителя. Даты — в формате ISO 8601.</p>
                      {domain === 'orders' ? (
                        <div className="mt-2 grid gap-2">
                          <p>Одна строка на позицию заказа. Повторите данные заказа для каждой позиции. При повторном импорте включите все позиции изменившегося заказа.</p>
                          <p className="break-words">Статусы заказа — <code>pending</code>, <code>processing</code>, <code>completed</code>, <code>cancelled</code>, <code>unknown</code>.</p>
                          <p className="break-words">Статусы оплаты — <code>unpaid</code>, <code>paid</code>, <code>partially_refunded</code>, <code>refunded</code>, <code>unknown</code>. Для выручки укажите подтверждённый статус оплаты. Чтобы заказ учитывался в динамике, укажите дату завершения.</p>
                        </div>
                      ) : domain === 'views' ? <p className="mt-2">Одна строка на товар и дату. Используйте тот же идентификатор, что в файле товаров. Укажите 0, если просмотров действительно не было. Повторная загрузка заменит число для той же пары товара и даты.</p>
                        : <p className="mt-2 break-words">Для публикации используйте <code>published</code>, <code>draft</code>, <code>archived</code> или <code>unknown</code>. Заполняйте необязательные поля, когда значения известны.</p>}
                    </details>
                    <button className="btn-primary" disabled={busy || running}><Icon name="upload" />Загрузить файл</button>
                  </form>
                ) : (
                  <div className="import-enable">
                    <p>Включите импорт, чтобы скачать шаблон и загрузить файл.</p>
                    <button className="btn-primary" disabled={busy} onClick={() => void act(async () => {
                      await api(`${source}/file-source`, 'POST')
                    })}><Icon name="upload" />Включить импорт файлов</button>
                  </div>
                )}
              </div>
              <aside className="import-status" aria-label="Состояние импорта">
                <div className="import-status-heading">
                  <h3>Импорт файлов</h3>
                  <span className="workspace-status" data-tone={data.status.active ? 'positive' : undefined}>{data.status.active ? 'Включён' : 'Выключен'}</span>
                </div>
                <dl>
                  <div><dt>Последний успешный импорт</dt><dd>{data.status.last_success_at ? timeLabel(data.status.last_success_at) : 'Файлы ещё не загружались'}</dd></div>
                  <div><dt>Импортировано товаров</dt><dd>{data.status.counts.products}</dd></div>
                  <div><dt>Импортировано заказов</dt><dd>{data.status.counts.orders}</dd></div>
                  <div><dt>Записей о просмотрах</dt><dd>{data.status.view_rows ?? 0}</dd></div>
                </dl>
                <p>Отдельные данные о покупателях, акциях и профиле продавца с площадки пока недоступны.</p>
                {data.status.active && <button className="btn-secondary" disabled={busy} onClick={() => void act(async () => {
                  await api(source, 'DELETE')
                  setNotice('Импорт выключен. Загруженные данные сохранены.')
                })}>Выключить импорт</button>}
              </aside>
            </div>
            {data.errors.length > 0 && (
              <div className="border-t border-stone-200 pt-4">
                <h3 className="font-semibold">Последние ошибки импорта</h3>
                <ul className="mt-2 grid gap-2 text-sm text-stone-700">
                  {data.errors.map((job) => <li key={job.id}>
                    <time dateTime={job.started_at}>{timeLabel(job.started_at)}</time>
                    {' · '}{job.domain === 'all' ? 'Все данные' : domains[job.domain]}{' · '}{job.error_message}
                  </li>)}
                </ul>
              </div>
            )}
          </>
        ) : !error && <p className="workspace-loading" role="status">Проверяем источник…</p>}
        <Failure error={error} />
        {!data && error && <button className="btn-secondary w-fit" disabled={busy} onClick={() => void act(async () => {})}>Повторить</button>}
        {(busy || running || notice) && <p role="status" className="import-notice">{busy || running ? 'Обрабатываем запрос…' : notice}{!busy && !running && notice?.startsWith('Импорт завершён') && <> <a href="#analytics?source=marketplace">Открыть аналитику</a></>}</p>}
      </section>
      {demo && <DemoSource />}
    </>
  )
}
