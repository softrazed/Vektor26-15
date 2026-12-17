import { dateLabel } from './api'
import type { FarmData, FarmRecord, Kind } from './api'
import { Icon } from './icons'

export const promotionStatuses: Record<string, string> = {
  planned: 'Запланирована',
  ready: 'Готова',
  completed: 'Завершена',
}

const quantity = new Intl.NumberFormat('ru')
const currency = new Intl.NumberFormat('ru', {
  style: 'currency', currency: 'RUB', minimumFractionDigits: 0, maximumFractionDigits: 2,
})
const shortDay = new Intl.DateTimeFormat('ru', { day: 'numeric', timeZone: 'Europe/Moscow' })
const shortMonth = new Intl.DateTimeFormat('ru', { month: 'long', timeZone: 'Europe/Moscow' })

type OpenRecord = (row: FarmRecord, remove?: boolean) => void

function RecordActions({ row, open }: { row: FarmRecord; open: OpenRecord }) {
  if (row.source === 'marketplace') return <span className="workspace-status">Из файла</span>
  return (
    <div className="record-actions">
      <button type="button" className="btn-secondary" onClick={() => open(row)}>Редактировать</button>
      <button type="button" className="btn-quiet" onClick={() => open(row, true)}>Удалить</button>
    </div>
  )
}

export function RecordViews({ kind, data, open }: { kind: Kind; data: FarmData; open: OpenRecord }) {
  const [saleSource, setSaleSource] = useState('')
  const productNames = new Map(data.products.map((item) => [item.id, item.name]))
  const productName = (row: FarmRecord) => productNames.get(String(row.product_id)) ?? 'Товар не указан'
  const hasImportedSales = kind === 'sales' && data.sales.some((row) => row.source === 'marketplace')
  const activeSource = saleSource || (hasImportedSales ? 'marketplace' : 'farm')
  const rows = kind === 'sales'
    ? data.sales.filter((row) => (row.source === 'marketplace') === (activeSource === 'marketplace'))
    : data[kind]

  if (kind === 'products') {
    return (
      <div className="catalog-grid">
        {rows.filter((row) => !row.catalog_missing).sort((a, b) => String(a.name).localeCompare(String(b.name), 'ru')).map((row) => (
          <article className="catalog-item" key={row.id}>
            <div className="catalog-item-title">
              <span className="workspace-icon"><Icon name="products" /></span>
              <div>
                <h2>{row.name}</h2>
                {!row.description && <span className="workspace-status" data-tone="attention">Без описания</span>}
              </div>
            </div>
            {row.description && <p className="record-copy">{row.description}</p>}
            <dl className="catalog-facts">
              <div><dt>Цена</dt><dd>{row.price == null ? '—' : currency.format(Number(row.price))}</dd></div>
              <div><dt>Остаток</dt><dd>{row.stock == null ? '—' : quantity.format(Number(row.stock)) + ' ед.'}</dd></div>
            </dl>
            {row.sales_review && <div className="catalog-note"><h3>Заметка о проверке продаж</h3><p className="record-copy">{row.sales_review}</p></div>}
            {row.description_draft && <div className="catalog-note"><h3>Черновик описания в кабинете</h3><p className="record-copy">{row.description_draft}</p></div>}
            {row.stock_plan && <div className="catalog-note"><h3>План по остаткам</h3><p className="record-copy">{row.stock_plan}</p></div>}
            <a className="btn-quiet" href={'#analytics?product=' + encodeURIComponent(row.id) + '&source=' + (row.source === 'marketplace' ? 'marketplace' : 'farm')}>Показатели товара</a>
            <RecordActions row={row} open={open} />
          </article>
        ))}
      </div>
    )
  }

  if (kind === 'sales') {
    const marketplace = activeSource === 'marketplace'
    const totals = rows.reduce((total, row) => ({
      unitCount: total.unitCount + Number(row.quantity),
      revenue: total.revenue + Number(row.revenue),
    }), { unitCount: 0, revenue: 0 })
    return (
      <section className="sales-ledger" aria-label="Записи о продажах">
        {hasImportedSales && <label className="mb-3">Источник<select value={activeSource} onChange={(event) => setSaleSource(event.target.value)}>
          <option value="marketplace">Файлы «Своё Родное»</option><option value="farm">Учёт фермы</option>
        </select></label>}
        <dl className="ledger-totals">
          <div><dt>{marketplace ? 'Выручка по позициям с известной суммой' : 'Выручка по всем записям'}</dt><dd>{rows.some((row) => row.revenue != null) ? currency.format(totals.revenue) : '—'}</dd></div>
          <div><dt>{marketplace ? 'Количество до распределения возвратов' : 'Продано по всем записям'}</dt><dd>{quantity.format(totals.unitCount)} шт.</dd></div>
        </dl>
        <div className="ledger-columns" aria-hidden="true">
          <span>Дата</span><span>Товар</span><span>Количество</span><span>Выручка</span><span>Действия</span>
        </div>
        <div className="ledger-entries">
          {[...rows].sort((a, b) => String(b.day).localeCompare(String(a.day))).map((row) => (
            <article className="ledger-row" key={row.id}>
              <time className="ledger-date" dateTime={String(row.day)}>{dateLabel(String(row.day))}</time>
              <h2>{productName(row)}</h2>
              <span className="ledger-units">{quantity.format(Number(row.quantity))} шт.</span>
              <strong className="ledger-revenue">{row.revenue == null ? '—' : currency.format(Number(row.revenue))}</strong>
              <RecordActions row={row} open={open} />
            </article>
          ))}
        </div>
        {rows.length === 0 && <p className="analytics-note mt-3">В этом источнике записей о продажах нет.</p>}
      </section>
    )
  }

  if (kind === 'promotions') {
    return (
      <ol className="promotion-schedule" role="list" aria-label="Акции по дате начала">
        {[...rows].sort((a, b) => String(a.starts).localeCompare(String(b.starts))).map((row) => {
          const start = new Date(String(row.starts))
          return (
            <li className="schedule-entry" key={row.id}>
              <time className="schedule-date" dateTime={String(row.starts)} aria-label={dateLabel(String(row.starts))}>
                <strong>{shortDay.format(start)}</strong><span>{shortMonth.format(start)}</span>
              </time>
              <div className="schedule-detail">
                <h2>{row.name}</h2>
                <p>{productName(row)}</p>
                <p>Окончание <time dateTime={String(row.ends)}>{dateLabel(String(row.ends))}</time></p>
              </div>
              <span className="workspace-status" data-tone={row.status === 'ready' ? 'positive' : row.status === 'planned' ? 'attention' : undefined}>
                {promotionStatuses[String(row.status)]}
              </span>
              <RecordActions row={row} open={open} />
            </li>
          )
        })}
      </ol>
    )
  }

  return (
    <div className="buyer-segments">
      {rows.map((row) => {
        const customers = Number(row.customers)
        const repeat = Number(row.repeat_customers)
        return (
          <article className="segment-row" key={row.id}>
            <div className="segment-name"><span className="workspace-icon"><Icon name="segments" /></span><h2>{row.name}</h2></div>
            <div className="segment-counts">
              <dl className="segment-facts">
                <div><dt>Покупателей</dt><dd>{quantity.format(customers)}</dd></div>
                <div><dt>Повторных</dt><dd>{quantity.format(repeat)}</dd></div>
              </dl>
              {customers > 0 && <meter value={repeat} max={customers} aria-label="Доля повторных покупателей" />}
            </div>
            <div className="segment-plan">
              <h3>План работы</h3>
              <p className="record-copy">{row.follow_up || 'План пока не добавлен'}</p>
            </div>
            <RecordActions row={row} open={open} />
          </article>
        )
      })}
    </div>
  )
}
import { useState } from 'react'
