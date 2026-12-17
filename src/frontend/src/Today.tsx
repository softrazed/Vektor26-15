import { useEffect, useState } from 'react'
import type { FormEvent } from 'react'
import { api, dateLabel, messageOf } from './api'
import type { Action, TodayData } from './api'
import { Icon } from './icons'
import type { IconName } from './icons'
import { EmptyState, Failure, Modal } from './ui'

const dayAndMonth = new Intl.DateTimeFormat('ru', { day: 'numeric', month: 'long', timeZone: 'Europe/Moscow' })
const shortDate = new Intl.DateTimeFormat('ru', { day: 'numeric', month: 'short', timeZone: 'Europe/Moscow' })
const weekday = new Intl.DateTimeFormat('ru', { weekday: 'long', timeZone: 'Europe/Moscow' })
const number = new Intl.NumberFormat('ru')

const category: Record<Action['kind'], { label: string; icon: IconName }> = {
  products: { label: 'Товары', icon: 'products' },
  sales: { label: 'Продажи', icon: 'sales' },
  promotions: { label: 'Акция', icon: 'promotions' },
  segments: { label: 'Покупатели', icon: 'segments' },
}

function cardContent(action: Action, day: string): {
  label: string; icon: IconName; status: string | null; value: string | null; negative?: boolean;
  description: string; signal: string; button: string;
} {
  const metric = action.summary?.metric
  if (metric?.kind === 'starts_on') {
    const starts = new Date(metric.value)
    const startsTomorrow = Date.parse(metric.value) - Date.parse(day) === 86_400_000
    const status = startsTomorrow ? 'Старт завтра' : metric.value === day ? 'Старт сегодня' : 'Старт скоро'
    return {
      ...category.promotions, status, value: shortDate.format(starts),
      description: startsTomorrow || metric.value === day ? status : 'Акция запланирована',
      signal: `Акция запланирована на ${dayAndMonth.format(starts)}. Проверьте готовность к запуску.`,
      button: 'Проверить акцию',
    }
  }
  if (metric?.kind === 'sales_change') {
    const drop = number.format(Math.abs(metric.value))
    const complete = action.signal.startsWith('За последние 7 полных дней')
    return {
      ...category.sales, status: 'Снижение продаж', value: `−${drop}%`, negative: true,
      description: complete ? 'За 7 полных дней к предыдущей неделе' : 'В среднем за день с записями',
      signal: complete ? action.signal : `Среднее за день с записями снизилось на ${drop}%.`, button: 'Разобрать продажи',
    }
  }
  if (metric?.kind === 'stock') {
    const value = `${number.format(metric.value)} шт.`
    return {
      ...category.products, status: 'Нужно описание', value,
      description: metric.value > 0 ? 'В наличии, без описания' : 'Нет в наличии, без описания',
      signal: `Остаток — ${value} Описание пустое.`, button: 'Добавить описание',
    }
  }
  return {
    ...category[action.input === 'sale' ? 'sales' : action.kind], status: null, value: null,
    description: action.signal, signal: action.signal,
    button: action.input === 'sale' ? 'Добавить продажу' : 'Открыть действие',
  }
}

function Recommendation({ action, day, featured, open }: {
  action: Action; day: string; featured?: boolean; open: (action: Action) => void
}) {
  const content = cardContent(action, day)
  const completed = action.status === 'confirmed'
  return (
    <li value={action.slot} className={'recommendation' + (featured ? ' featured-action' : '')}>
      {featured && <span className="today-art feature-art" aria-hidden="true" />}
      <div className="recommendation-content">
        {featured && (
          <div className="feature-meta">
            {content.status && !completed && <span className="feature-status">{content.status}</span>}
            <span>{completed ? 'Итог дня' : 'Главное на сегодня'}</span>
          </div>
        )}
        <div className="recommendation-kind">
          <span className="recommendation-icon"><Icon name={content.icon} /></span>
          <span>{content.label}</span>
        </div>
        <div className="recommendation-heading">
          <h3>
            {action.summary ? (
              <><span className="action-title">{action.title}</span><span className="summary-title">{action.summary.name}</span></>
            ) : action.title}
          </h3>
          {content.value && <strong className="recommendation-value" data-negative={content.negative || undefined}>{content.value}</strong>}
        </div>
        <p className="recommendation-description">
          <span className="action-title">{content.signal}</span>
          <span className="summary-title">{content.description}</span>
        </p>
        {completed && <span className="recommendation-completed"><Icon name="check" />Выполнено</span>}
        <div className="recommendation-controls">
          <button type="button" className="recommendation-open" onClick={() => open(action)}>
            {completed ? 'Подробнее' : featured && content.button !== 'Открыть действие' ? (
              <>
                <span className="action-title">Открыть действие</span>
                <span className="summary-title">{content.button}</span>
              </>
            ) : content.button}
          </button>
          <a className="recommendation-chat" href={'#chat?action=' + action.id} aria-label={'Спросить в чате: ' + action.title} title="Спросить в чате">
            <Icon name="chat" />
            <span>Спросить в чате</span>
          </a>
        </div>
      </div>
    </li>
  )
}

function ActionReasoning({ action }: { action: Action }) {
  return (
    <dl className="action-reasoning">
      <div><dt>Сигнал</dt><dd>{action.signal}</dd></div>
      <div><dt>Почему сейчас</dt><dd>{action.priority}</dd></div>
      <div><dt>Что даст действие</dt><dd>{action.effect}</dd></div>
      {action.limit && <div><dt>Ограничения данных</dt><dd>{action.limit}</dd></div>}
    </dl>
  )
}

export function Today({ demo, farmName }: { demo: boolean; farmName?: string }) {
  const [data, setData] = useState<TodayData>()
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')
  const [editing, setEditing] = useState<{ action: Action; dismiss: boolean; day: string }>()
  const [busy, setBusy] = useState(false)
  const [dialogError, setDialogError] = useState('')

  const load = () => api<TodayData>('/today').then(setData).catch((err) => setError(messageOf(err)))
  useEffect(() => { void load() }, [])
  useEffect(() => {
    if (!data?.demo_import_pending) return
    const timer = window.setTimeout(() => { void load() }, 1000)
    return () => window.clearTimeout(timer)
  }, [data])

  function open(action: Action) {
    if (!data) return
    setDialogError('')
    setEditing({ action, dismiss: false, day: data.day })
  }

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (!editing || editing.action.status !== 'pending' || busy) return
    const form = new FormData(event.currentTarget)
    const { action, dismiss } = editing
    const body = action.input === 'sale' && !dismiss
      ? { quantity: Number(form.get('quantity')), revenue: Number(form.get('revenue')) }
      : { text: String(form.get('text') || '') }
    setBusy(true)
    setDialogError('')
    setError('')
    try {
      await api('/actions/' + action.id + (dismiss ? '/dismiss' : '/confirm'), 'POST',
        dismiss ? body : { ...body, expected_day: editing.day })
      setEditing(undefined)
      setNotice(dismiss ? 'Рекомендация скрыта.' : 'Действие выполнено и сохранено в журнале.')
      await load()
    } catch (err) {
      setDialogError(messageOf(err))
      await load()
    } finally {
      setBusy(false)
    }
  }

  const [featured, ...remaining] = [...(data?.actions ?? [])].sort((a, b) => (
    Number(a.status === 'confirmed') - Number(b.status === 'confirmed') || a.slot - b.slot
  ))
  const date = data ? new Date(data.day) : null
  const recommendationCount = data?.actions.length ?? 0

  return (
    <>
      <header className="today-heading">
        <div className="today-intro">
          <h1><span className="action-title">Сегодня</span><span className="summary-title">Обзор дня</span></h1>
          <div className="today-meta">
            {date && data && (
              <time dateTime={data.day} aria-label={dateLabel(data.day)}>
                <span className="date-icon"><Icon name="calendar" /></span>
                <span className="weekday">{weekday.format(date)}, </span>{dayAndMonth.format(date)}
              </time>
            )}
            {demo && <span className="today-demo" title="Синтетические данные" aria-label="Демо: синтетические данные">Демо</span>}
          </div>
          <span className="today-art intro-art" aria-hidden="true" />
        </div>
      </header>
      <div className="today-body">
        <Failure error={error} />
        {error && <button className="btn-secondary mt-3" onClick={() => { setError(''); void load() }}>Обновить</button>}
        {notice && <p className="mb-4 text-sm text-green-800" role="status">{notice}</p>}
        {!data && !error && <p className="workspace-loading" role="status">Загружаем рекомендации…</p>}
        {data?.demo_import_pending && <p className="workspace-loading" role="status">Загружаем данные из демо API…</p>}
        {data && !data.demo_import_pending && data.actions.length === 0 && (
          <EmptyState icon="calendar" title="Пока нет действий на сегодня" action={data.has_dismissed ? (
            <a className="btn-secondary" href="#journal">Открыть журнал <Icon name="arrow" /></a>
          ) : data.has_catalog ? (
            <a className="btn-secondary" href="#analytics">Открыть аналитику <Icon name="arrow" /></a>
          ) : (
            <a className="btn-secondary" href="#sources">Загрузить данные <Icon name="arrow" /></a>
          )}>
            {data.has_dismissed ? 'Отклонённые рекомендации можно вернуть из журнала.'
              : data.has_catalog ? 'По текущим данным подходящих задач нет. Динамика продаж доступна в аналитике.'
              : <>Загрузите товары и заказы или <a className="underline" href="#products">добавьте товар вручную</a>.</>}
          </EmptyState>
        )}
        {data && featured && (
          <section aria-labelledby="recommendations-title">
            <div className="recommendation-section-heading">
              <h2 id="recommendations-title">Рекомендации <span>{recommendationCount}</span></h2>
              <p>По приоритету</p>
            </div>
            <ol className="recommendation-list" role="list" aria-label="Рекомендации по приоритету">
              <Recommendation action={featured} day={data.day} featured open={open} />
              {remaining.length > 0 && (
                <li className="secondary-heading" role="presentation" aria-hidden="true">
                  {remaining.length === 2 ? 'Ещё две задачи' : 'Ещё одна задача'}
                </li>
              )}
              {remaining.map((action) => <Recommendation key={action.id} action={action} day={data.day} open={open} />)}
            </ol>
          </section>
        )}
        {(farmName || demo) && (
          <footer className="today-footer">
            {farmName && <span className="action-title">{farmName}{demo && ' · '}</span>}
            {demo && <span>Синтетические данные</span>}
          </footer>
        )}
      </div>
      {editing && (
        <Modal title={editing.dismiss ? 'Отклонить рекомендацию' : editing.action.status === 'confirmed' ? 'Выполненное действие' : 'Подтвердить действие'} close={() => setEditing(undefined)} busy={busy}>
          <form onSubmit={submit} className="grid gap-4">
            <div>
              <p className="font-semibold">{editing.action.title}</p>
              {editing.dismiss ? <p className="mt-1 text-sm text-stone-600">Рекомендация исчезнет из подборки. Её можно вернуть из журнала.</p>
                : <ActionReasoning action={editing.action} />}
            </div>
            {editing.action.status === 'confirmed' ? (
              <button type="button" className="btn-secondary" onClick={() => setEditing(undefined)}>Закрыть</button>
            ) : (
              <>
                {!editing.dismiss && <p className="action-change">{editing.action.change}</p>}
                {!editing.dismiss && editing.action.rule === 'promotion_due' && (
                  <p className="record-copy">Перед отметкой проверьте остаток, цену по акции и условия участия в кабинете продавца.</p>
                )}
                {!editing.dismiss && editing.action.rule === 'sales_drop' && (
                  <a className="btn-secondary" href={`#analytics?product=${encodeURIComponent(editing.action.target_id)}&source=${editing.action.target_id.startsWith('market-') ? 'marketplace' : 'farm'}`}>
                    Посмотреть продажи и просмотры товара <Icon name="arrow" />
                  </a>
                )}
                {!editing.dismiss && editing.action.input === 'sale' ? (
                  <>
                    <label>Количество, шт.<input name="quantity" type="number" min="1" max="1000000000" required /></label>
                    <label>Выручка, ₽<input name="revenue" type="number" min="0" max="1000000000" step="0.01" required /></label>
                  </>
                ) : (editing.dismiss || editing.action.input) && (
                  <label>
                    {editing.dismiss ? 'Причина (необязательно)' : editing.action.input === 'description' ? 'Описание товара' : 'Заметка'}
                    <textarea name="text" rows={4} maxLength={1500} required={!editing.dismiss} />
                  </label>
                )}
                <Failure error={dialogError} />
                <div className="flex flex-wrap gap-2">
                  <button className="btn-primary" disabled={busy}>{editing.dismiss ? 'Скрыть' : 'Подтвердить'}</button>
                  <button type="button" className="btn-secondary" disabled={busy} onClick={() => setEditing(undefined)}>Закрыть без изменений</button>
                  {!editing.dismiss && (
                    <button type="button" className="btn-quiet" disabled={busy} onClick={() => { setDialogError(''); setEditing({ ...editing, dismiss: true }) }}>
                      Скрыть рекомендацию
                    </button>
                  )}
                </div>
              </>
            )}
          </form>
        </Modal>
      )}
    </>
  )
}
