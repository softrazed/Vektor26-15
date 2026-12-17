import { useEffect, useState } from 'react'
import type { FormEvent } from 'react'
import { api, dateLabel, messageOf } from './api'
import { EmptyState, Failure, Modal, PageHeader } from './ui'

type Source = 'farm' | 'marketplace'
type Metric = 'revenue' | 'orders' | 'units' | 'views'
type Day = { day: string } & Record<Metric, number | null>
type Product = {
  id: string
  name: string
  units: number | null
  revenue: number | null
  revenue_incomplete: boolean
  views: number | null
  view_days: number
  orders_per_100_views: number | null
  stock: number | null
  unit_cost: number | null
  unit_contribution: number | null
  stock_threshold: number | null
}

type Overview = {
  source: Source
  sources: Source[]
  synthetic: boolean
  start: string
  end: string
  coverage: { starts: string; ends: string } | null
  order_gaps: number
  view_days: number
  summary: Record<Metric | 'average_order', number | null>
  previous: { start: string; end: string; revenue: number; orders: number } | null
  series: Day[]
  product_series: Day[] | null
  products: Product[]
}

const labels = {
  revenue: 'Выручка',
  orders: 'Завершённые заказы с оплатой',
  units: 'Продано, ед.',
  views: 'Просмотры',
} satisfies Record<Metric, string>
const metrics: Metric[] = ['revenue', 'orders', 'units', 'views']
const currency = new Intl.NumberFormat('ru', {
  style: 'currency', currency: 'RUB', maximumFractionDigits: 2,
})
const number = new Intl.NumberFormat('ru', { maximumFractionDigits: 3 })
const percentage = new Intl.NumberFormat('ru', { style: 'percent', signDisplay: 'exceptZero', maximumFractionDigits: 0 })
const shortDay = new Intl.DateTimeFormat('ru', {
  day: 'numeric', month: 'short', timeZone: 'Europe/Moscow',
})

function display(value: number | null, metric?: Metric) {
  if (value === null) return '—'
  return metric === 'revenue' ? currency.format(value) : number.format(value)
}

function SalesChart({ data, metric, series }: { data: Overview; metric: Metric; series: Day[] }) {
  const values = series.map((point) => point[metric])
  if (values.every((value) => value === null)) {
    return <p className="analytics-chart-empty">За этот период данных нет.</p>
  }
  const maximum = Math.max(0, ...values.map((value) => value ?? 0))
  const height = Math.max(1, maximum)
  return (
    <>
      <div className="analytics-chart" role="img" aria-label={labels[metric] + ' по дням. Точные значения в таблице под графиком.'}>
        <div className="analytics-axis" aria-hidden="true">
          <span>{display(height, metric)}</span>
          <span>{display(height / 2, metric)}</span>
          <span>0</span>
        </div>
        <div className="analytics-plot" aria-hidden="true">
          <div className="analytics-bars">
            {series.map((point) => {
              const value = point[metric]
              return (
                <div className="analytics-bar-track" key={point.day}
                  title={dateLabel(point.day) + ' · ' + (value === null ? 'Нет данных' : display(value, metric))}>
                  {value !== null && <span className="analytics-bar" style={{ height: Math.max(1, value / height * 100) + '%' }} />}
                </div>
              )
            })}
          </div>
          <div className="analytics-chart-dates">
            <time dateTime={data.start}>{shortDay.format(new Date(data.start))}</time>
            <time dateTime={data.end}>{shortDay.format(new Date(data.end))}</time>
          </div>
        </div>
      </div>
      <details className="analytics-chart-details">
        <summary>Значения по дням</summary>
        <table>
          <thead><tr><th scope="col">Дата</th><th scope="col">{labels[metric]}</th></tr></thead>
          <tbody>{series.map((point) => (
            <tr key={point.day}><td>{dateLabel(point.day)}</td><td>{display(point[metric], metric)}</td></tr>
          ))}</tbody>
        </table>
      </details>
    </>
  )
}

export function Analytics({ productId, initialSource }: { productId: string | null; initialSource?: Source }) {
  const [period, setPeriod] = useState(14)
  const [ending, setEnding] = useState('')
  const [source, setSource] = useState<Source | ''>(initialSource ?? '')
  const [metric, setMetric] = useState<Metric>('revenue')
  const [selectedProduct, setSelectedProduct] = useState(productId ?? '')
  const [data, setData] = useState<Overview>()
  const [reload, setReload] = useState(0)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [editing, setEditing] = useState<Product | 'coverage'>()
  const [formError, setFormError] = useState('')
  const [notice, setNotice] = useState('')
  const [saving, setSaving] = useState(false)
  const [sort, setSort] = useState<'revenue' | 'views' | 'units' | 'unit_contribution'>('revenue')

  useEffect(() => {
    let active = true
    setLoading(true)
    setError('')
    const query = new URLSearchParams({ days: String(period) })
    if (source) query.set('source', source)
    if (ending) query.set('ending', ending)
    if (selectedProduct) query.set('product', selectedProduct)
    api<Overview>('/analytics?' + query)
      .then((result) => { if (active) setData(result) })
      .catch((err) => { if (active) { setData(undefined); setError(messageOf(err)) } })
      .finally(() => { if (active) setLoading(false) })
    return () => { active = false }
  }, [period, source, ending, selectedProduct, reload])

  async function save(event?: FormEvent<HTMLFormElement>) {
    event?.preventDefault()
    if (!editing || saving) return
    const values = event ? new FormData(event.currentTarget) : null
    setSaving(true)
    setFormError('')
    setNotice('')
    try {
      if (editing === 'coverage') {
        await api('/analytics/coverage', values ? 'PUT' : 'DELETE', values && {
          starts: values.get('starts'), ends: values.get('ends'),
        } || undefined)
      } else if (values) {
        const unitCost = String(values.get('unit_cost') || '')
        const stockThreshold = String(values.get('stock_threshold') || '')
        await api('/products/' + editing.id + '/planning', 'PUT', {
          unit_cost: unitCost || null, stock_threshold: stockThreshold || null,
        })
      }
      setEditing(undefined)
      setNotice('Настройки сохранены.')
      setReload((value) => value + 1)
    } catch (err) {
      setFormError(messageOf(err))
    } finally {
      setSaving(false)
    }
  }

  const products = [...(data?.products ?? [])].sort((a, b) => {
    if (productId && (a.id === productId || b.id === productId) && a.id !== b.id) {
      return a.id === productId ? -1 : 1
    }
    return (b[sort] ?? -Infinity) - (a[sort] ?? -Infinity) || a.name.localeCompare(b.name, 'ru')
  })

  return (
    <>
      <PageHeader title="Аналитика продаж" icon="sales" actions={<a className="btn-secondary" href="#sources">Загрузить данные</a>}>
        Динамика продаж, просмотры карточек и показатели по товарам.
      </PageHeader>
      <div className="analytics-toolbar">
        <label>Период<select value={period} onChange={(event) => setPeriod(Number(event.target.value))}>
          {[7, 14, 30, 90].map((days) => <option key={days} value={days}>{days} дн.</option>)}
        </select></label>
        <label>Конец периода<input type="date" value={ending} onChange={(event) => setEnding(event.target.value)} /></label>
        <label>Источник<select value={source || data?.source || 'farm'} onChange={(event) => { setSelectedProduct(''); setSource(event.target.value as Source) }}>
          <option value="farm">Учёт фермы</option>
          <option value="marketplace">Файлы «Своё Родное»</option>
        </select></label>
      </div>
      <Failure error={error} />
      {error && <button className="btn-secondary mt-3" onClick={() => setReload((value) => value + 1)}>Повторить</button>}
      {notice && <p className="analytics-note" role="status">{notice}</p>}
      {loading && <p className="workspace-loading" role="status">Загружаем аналитику…</p>}
      {!loading && data && (
        <div className="analytics-workspace">
          <div className="analytics-context">
            <p>{dateLabel(data.start)} — {dateLabel(data.end)}{data.synthetic && ' · Синтетические данные'}</p>
            {data.source === 'marketplace' && <button className="btn-secondary" onClick={() => { setFormError(''); setEditing('coverage') }}>Период полной выгрузки заказов</button>}
          </div>
          <dl className="analytics-summary">
            {metrics.map((key) => (
              <div key={key}><dt>{labels[key]}</dt><dd>{display(data.summary[key], key)}</dd>
                {data.previous && (key === 'orders' || key === 'revenue') && data.previous[key] > 0 && data.summary[key] !== null && (
                  <small title={`Сравнение с периодом ${dateLabel(data.previous.start)} — ${dateLabel(data.previous.end)}`}>
                    {percentage.format(data.summary[key] / data.previous[key] - 1)} к предыдущему периоду
                  </small>
                )}
              </div>
            ))}
            {data.source === 'marketplace' && (
              <div><dt>Средний чек</dt><dd>{display(data.summary.average_order, 'revenue')}</dd></div>
            )}
          </dl>
          <p className="analytics-note">
            {data.source === 'marketplace'
              ? 'Выручка по завершённым оплаченным заказам за вычетом учтённых возвратов. Количество товаров указано до распределения возвратов. Просмотры доступны за ' + data.view_days + ' дн.'
              : data.synthetic ? 'Просмотры демо-фермы синтетические. В файлах можно загрузить реальные просмотры.' : 'В ручном учёте есть выручка и количество продаж. Для заказов и просмотров выберите файлы «Своё Родное».'}
            {' '}«—» означает отсутствие данных за период.
          </p>
          {data.order_gaps > 0 && <p className="analytics-note">Заказы с неизвестным статусом, оплатой или датой завершения: {data.order_gaps}. Сравнение полных периодов и расчёт заказов на 100 просмотров пока недоступны.</p>}
          <section className="analytics-panel" aria-labelledby="analytics-trend-title">
            <div className="analytics-panel-heading">
              <h2 id="analytics-trend-title">Динамика</h2>
              <label>Показатель<select value={metric} onChange={(event) => setMetric(event.target.value as Metric)}>
                {metrics.map((key) => <option key={key} value={key}>{labels[key]}</option>)}
              </select></label>
              <label>Товар<select value={selectedProduct} onChange={(event) => setSelectedProduct(event.target.value)}>
                <option value="">Все товары</option>
                {data.products.map((item) => <option key={item.id} value={item.id}>{item.name}</option>)}
              </select></label>
            </div>
            <SalesChart data={data} metric={metric} series={data.product_series ?? data.series} />
          </section>
          <section className="analytics-panel" aria-labelledby="analytics-products-title">
            <div className="analytics-panel-heading">
              <h2 id="analytics-products-title">Товары</h2>
              <label>Сортировка<select value={sort} onChange={(event) => setSort(event.target.value as typeof sort)}>
                <option value="revenue">По выручке</option>
                <option value="views">По просмотрам</option>
                <option value="units">По продажам</option>
                <option value="unit_contribution">По остатку с единицы</option>
              </select></label>
            </div>
            {products.length === 0 ? <EmptyState icon="products" title="Товаров пока нет" action={<a href="#sources" className="btn-secondary">Загрузить файл</a>}>
              Товары и показатели появятся после загрузки данных или внесения записей в кабинет.
            </EmptyState> : <>
              <div className="analytics-table-wrap" tabIndex={0} role="region" aria-label="Показатели по товарам">
                <table className="analytics-table">
                  <thead><tr>{['Товар', 'Выручка', 'Продано, ед.', 'Просмотры', 'Остаток', 'Цена минус затраты', 'Настройки'].map((label) => <th key={label} scope="col">{label}</th>)}</tr></thead>
                  <tbody>{products.map((product) => (
                    <tr key={product.id} data-selected={product.id === productId || undefined}>
                      <th scope="row"><button className="analytics-product-link" onClick={() => setSelectedProduct(product.id)}>{product.name}</button></th>
                      <td>{display(product.revenue, 'revenue')}{product.revenue_incomplete && <small>Часть сумм неизвестна</small>}</td>
                      <td>{display(product.units)}</td>
                      <td>{display(product.views)}{product.views !== null && <small>{product.view_days} дн. с данными</small>}
                        {product.orders_per_100_views !== null && <small>{display(product.orders_per_100_views)} заказов на 100 просмотров</small>}
                      </td>
                      <td>{display(product.stock)}{product.stock !== null && product.stock_threshold !== null && product.stock <= product.stock_threshold && <small>Достигнут порог</small>}</td>
                      <td>{display(product.unit_contribution, 'revenue')}</td>
                      <td><button className="btn-quiet" onClick={() => { setFormError(''); setEditing(product) }}>Затраты и порог<span className="sr-only"> · {product.name}</span></button></td>
                    </tr>
                  ))}</tbody>
                </table>
              </div>
              <p className="analytics-note">«Цена минус затраты» использует текущую цену и указанные затраты на единицу. Заказы на 100 просмотров сравнивают два счётчика за одинаковый период, если оба полные.</p>
            </>}
          </section>
        </div>
      )}
      {editing && <Modal title={editing === 'coverage' ? 'Период полной выгрузки заказов' : editing.name} close={() => setEditing(undefined)} busy={saving}>
        <form className="grid gap-4" onSubmit={save}>
          {editing === 'coverage' ? <>
            <p>Укажите период, за который в кабинете есть все заказы. Внутри него дни без оплаченных заказов будут учитываться как ноль.</p>
            <label>Начало<input required type="date" name="starts" defaultValue={data?.coverage?.starts} /></label>
            <label>Окончание<input required type="date" name="ends" defaultValue={data?.coverage?.ends} /></label>
          </> : <>
            <label>Затраты на единицу, ₽<input type="number" min="0" max="99999999999999" step=".01" name="unit_cost" defaultValue={editing.unit_cost ?? ''} /></label>
            <label>Порог пополнения, ед.<input type="number" min="0" max="999999999999" step=".001" name="stock_threshold" defaultValue={editing.stock_threshold ?? ''} /></label>
            <p>В затраты можно включить себестоимость, упаковку и комиссию. При достижении порога остатка появится рекомендация проверить запасы.</p>
          </>}
          <Failure error={formError} />
          <div className="flex flex-wrap gap-2">
            <button className="btn-primary" disabled={saving}>Сохранить</button>
            {editing === 'coverage' && data?.coverage && <button className="btn-quiet" type="button" disabled={saving} onClick={() => void save()}>Сбросить период</button>}
            <button className="btn-secondary" type="button" disabled={saving} onClick={() => setEditing(undefined)}>Отмена</button>
          </div>
        </form>
      </Modal>}
    </>
  )
}
