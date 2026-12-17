import { StrictMode, useEffect, useState } from 'react'
import type { FormEvent } from 'react'
import { createRoot } from 'react-dom/client'
import { api, ApiError, messageOf, sections } from './api'
import type { Account, Kind } from './api'
import { Analytics } from './Analytics'
import { Chat } from './Chat'
import { DataSources } from './DataSources'
import { Icon } from './icons'
import type { IconName } from './icons'
import { Journal } from './Journal'
import { Records } from './Records'
import { Today } from './Today'
import { Failure, Modal } from './ui'
import './styles.css'
import './workspace.css'

const pages = { today: 'Сегодня', ...sections, analytics: 'Аналитика продаж', chat: 'Пэтрик', journal: 'Журнал', sources: 'Источники данных' }
type Page = keyof typeof pages

const pageIcons: Record<Page, IconName> = {
  today: 'home', products: 'products', sales: 'sales', promotions: 'promotions',
  segments: 'segments', analytics: 'sales', chat: 'chat', journal: 'journal', sources: 'sources',
}
const desktopPages: Page[] = ['today', 'products', 'analytics', 'promotions', 'chat', 'journal']
const mobilePages: Page[] = ['today', 'products', 'analytics', 'chat']

function Brand() {
  return (
    <span className="brand">
      <img src="/cabbage-mark.webp" alt="" width="34" height="32" />
      Капусточка
    </span>
  )
}

function CabinetNav({ page, mobile = false }: { page: Page; mobile?: boolean }) {
  const primary = mobile ? mobilePages : desktopPages
  const more = (Object.keys(pages) as Page[]).filter((id) => !primary.includes(id))

  function link(id: Page) {
    return (
      <a key={id} href={'#' + id} className="nav-link" aria-current={page === id ? 'page' : undefined}
        onClick={(event) => { event.currentTarget.closest('details')?.removeAttribute('open') }}>
        <span className="nav-icon"><Icon name={pageIcons[id]} /></span>
        {mobile && id === 'analytics' ? 'Аналитика' : pages[id]}
      </a>
    )
  }

  return (
    <nav className={mobile ? 'cabinet-nav mobile-nav' : 'cabinet-nav desktop-nav'} aria-label="Разделы кабинета">
      {primary.map(link)}
      <details className="nav-more" key={page}
        onBlur={(event) => {
          if (!event.currentTarget.contains(event.relatedTarget)) event.currentTarget.open = false
        }}
        onKeyDown={(event) => {
          if (event.key !== 'Escape' || !event.currentTarget.open) return
          event.currentTarget.open = false
          event.currentTarget.querySelector('summary')?.focus()
        }}>
        <summary className="nav-link" data-active={more.includes(page) || undefined}>
          {mobile && <span className="nav-icon"><Icon name="more" /></span>}
          Ещё
          {!mobile && <Icon name="chevron" />}
        </summary>
        <div className="nav-overflow">{more.map(link)}</div>
      </details>
    </nav>
  )
}

function readRoute() {
  const [hash, query] = location.hash.slice(1).split('?', 2)
  const page = Object.hasOwn(pages, hash) ? hash as Page : 'today'
  const search = new URLSearchParams(query)
  const actionId = search.get('action')
  const source = search.get('source')
  const analyticsSource: 'marketplace' | 'farm' | undefined = source === 'marketplace' || source === 'farm' ? source : undefined
  return { page, productId: search.get('product'), source: analyticsSource, actionId: actionId && /^[a-f0-9]{24}$/.test(actionId) ? actionId : null }
}

function SignIn({ signedIn }: { signedIn: (account: Account) => void }) {
  const [register, setRegister] = useState(false)
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (busy) return
    const values = new FormData(event.currentTarget)
    const credentials = { email: values.get('email'), password: values.get('password') }
    const body = register
      ? { ...credentials, farm_name: values.get('farm_name'), demo: values.has('demo') }
      : credentials
    setBusy(true)
    setError('')
    try {
      signedIn(await api<Account>(register ? '/auth/register' : '/auth/login', 'POST', body))
    } catch (err) {
      setError(messageOf(err))
    } finally {
      setBusy(false)
    }
  }

  return (
    <main className="auth-layout">
      <div className="auth-feature">
        <p>Приоритеты фермы на сегодня</p>
        <img src="/cabbage-hero.webp" alt="" width="800" height="533" />
      </div>
      <section className="auth-entry" aria-labelledby="auth-title">
        <Brand />
        <h1 id="auth-title">{register ? 'Создать аккаунт' : 'Войти в кабинет'}</h1>
        <form onSubmit={submit} className="auth-form">
          {register && <label>Название фермы<input name="farm_name" maxLength={120} required /></label>}
          <label>Электронная почта<input type="email" name="email" autoComplete="email" maxLength={254} required /></label>
          <label>
            Пароль
            <input type="password" name="password" autoComplete={register ? 'new-password' : 'current-password'} minLength={10} maxLength={128}
              aria-describedby={register ? 'password-hint' : undefined} required />
          </label>
          {register && (
            <>
              <p id="password-hint" className="auth-hint">Пароль должен содержать минимум 10 символов.</p>
              <label className="auth-demo">
                <input type="checkbox" name="demo" />
                Попробовать на примере фермы (вымышленные данные)
              </label>
            </>
          )}
          <Failure error={error} />
          <button className="btn-primary auth-submit" disabled={busy}>{register ? 'Создать аккаунт' : 'Войти'} <Icon name="arrow" /></button>
        </form>
        <button type="button" className="btn-quiet auth-switch" disabled={busy} onClick={() => { setRegister(!register); setError('') }}>
          {register ? 'У меня уже есть аккаунт' : 'Зарегистрироваться'}
        </button>
      </section>
    </main>
  )
}

function App() {
  const [account, setAccount] = useState<Account | null>()
  const [error, setError] = useState('')
  const [route, setRoute] = useState(readRoute)
  const [settings, setSettings] = useState(false)
  const [signingOut, setSigningOut] = useState(false)
  const load = () => {
    setError('')
    api<Account>('/auth/me').then(setAccount).catch((err) => {
      if (err instanceof ApiError && err.status === 401) setAccount(null)
      else setError(messageOf(err))
    })
  }
  useEffect(load, [])
  useEffect(() => {
    const changed = () => setRoute(readRoute())
    window.addEventListener('hashchange', changed)
    return () => window.removeEventListener('hashchange', changed)
  }, [])
  useEffect(() => { window.scrollTo(0, 0) }, [route.page])

  async function signOut() {
    if (signingOut) return
    setSigningOut(true)
    setError('')
    try {
      await api('/auth/logout', 'POST')
      location.hash = 'today'
      setSettings(false)
      setAccount(null)
    } catch (err) {
      setError(messageOf(err))
    } finally {
      setSigningOut(false)
    }
  }

  if (account === null) return <SignIn signedIn={setAccount} />
  if (!account) return (
    <main className="mx-auto max-w-lg p-5">
      {error ? <><Failure error={error} /><button className="btn-secondary mt-3" onClick={load}>Повторить</button></>
        : <p>Открываем кабинет…</p>}
    </main>
  )

  const { page, actionId, productId, source } = route
  return (
    <div className="cabinet">
      <header className="cabinet-header">
        <div className="cabinet-bar">
          <a href="#today" className="brand-link" aria-label="Капусточка — сегодня"><Brand /></a>
          <CabinetNav page={page} />
          <div className="cabinet-account">
            <span className="farm-name" title={account.farm_name}><Icon name="farm" /><span>{account.farm_name}</span></span>
            <button type="button" className="settings-button" aria-label="Настройки" onClick={() => { setError(''); setSettings(true) }}>
              <Icon name="settings" />
            </button>
          </div>
        </div>
      </header>
      <main className={'cabinet-main' + (page === 'today' ? ' cabinet-today' : '')}>
        {!settings && <Failure error={error} />}
        {page === 'today' ? <Today demo={account.demo} farmName={account.farm_name} />
          : page === 'analytics' ? <Analytics key={(productId ?? '') + (source ?? '')} productId={productId} initialSource={source} />
          : page === 'chat' ? <Chat actionId={actionId} />
          : page === 'journal' ? <Journal />
          : page === 'sources' ? <DataSources demo={account.demo} />
          : <Records key={page} kind={page as Kind} />}
      </main>
      <CabinetNav page={page} mobile />
      {settings && (
        <Modal title="Настройки" close={() => setSettings(false)} busy={signingOut}>
          <div className="settings-profile">
            <span className="workspace-icon"><Icon name="farm" /></span>
            <div>
              <h3>{account.farm_name}</h3>
              <p>{account.email}</p>
              {account.demo && <span className="workspace-status" data-tone="positive">Синтетические данные</span>}
            </div>
          </div>
          <div className="settings-options">
            <a href={signingOut ? undefined : '#sources'} aria-disabled={signingOut || undefined} onClick={() => { if (!signingOut) setSettings(false) }}>
              <Icon name="sources" /><span>Источники данных</span><Icon name="arrow" />
            </a>
            <button type="button" disabled={signingOut} onClick={signOut}><Icon name="logout" /><span>{signingOut ? 'Выходим из кабинета…' : 'Выйти из кабинета'}</span></button>
          </div>
          <Failure error={error} />
        </Modal>
      )}
    </div>
  )
}

const container = document.getElementById('root')
if (!container) throw new Error('Missing root element')
createRoot(container).render(<StrictMode><App /></StrictMode>)
