import { StrictMode, useEffect, useState } from 'react'
import type { FormEvent } from 'react'
import { createRoot } from 'react-dom/client'
import { api, ApiError, messageOf, sections } from './api'
import type { Account, Kind } from './api'
import { Chat } from './Chat'
import { DataSources } from './DataSources'
import { Journal } from './Journal'
import { Records } from './Records'
import { Today } from './Today'
import { Failure } from './ui'
import './styles.css'

const pages = { today: 'Сегодня', ...sections, chat: 'Чат', journal: 'Журнал', sources: 'Источники данных' }
type Page = keyof typeof pages

function readRoute() {
  const [hash, query] = location.hash.slice(1).split('?', 2)
  const page = Object.hasOwn(pages, hash) ? hash as Page : 'today'
  const actionId = new URLSearchParams(query).get('action')
  return { page, actionId: actionId && /^[a-f0-9]{24}$/.test(actionId) ? actionId : null }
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
    <main className="mx-auto flex min-h-dvh max-w-md flex-col justify-center p-5">
      <div className="mb-6">
        <p className="mb-1 text-sm font-medium text-green-800">Кабинет фермера</p>
        <h1 className="text-4xl font-semibold tracking-tight">Капусточка</h1>
      </div>
      <form onSubmit={submit} className="panel grid gap-4">
        <h2 className="text-xl font-semibold">{register ? 'Создать аккаунт' : 'Войти в кабинет'}</h2>
        {register && <label>Название фермы<input name="farm_name" maxLength={120} required /></label>}
        <label>Электронная почта<input type="email" name="email" autoComplete="email" maxLength={254} required /></label>
        <label>
          Пароль
          <input type="password" name="password" autoComplete={register ? 'new-password' : 'current-password'} minLength={10} maxLength={128} required />
        </label>
        {register && (
          <>
            <p className="-mt-2 text-xs text-stone-600">Пароль должен содержать минимум 10 символов.</p>
            <label className="flex items-start gap-2">
              <input className="mt-1" type="checkbox" name="demo" />
              Загрузить пример фермы с синтетическими данными
            </label>
          </>
        )}
        <Failure error={error} />
        <button className="btn-primary w-full" disabled={busy}>{register ? 'Создать аккаунт' : 'Войти'}</button>
        <button
          type="button"
          className="btn-quiet"
          disabled={busy}
          onClick={() => { setRegister(!register); setError('') }}
        >
          {register ? 'У меня уже есть аккаунт' : 'Зарегистрироваться'}
        </button>
      </form>
    </main>
  )
}

function App() {
  const [account, setAccount] = useState<Account | null>()
  const [error, setError] = useState('')
  const [route, setRoute] = useState(readRoute)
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

  async function signOut() {
    try {
      await api('/auth/logout', 'POST')
      location.hash = 'today'
      setAccount(null)
    } catch (err) {
      setError(messageOf(err))
    }
  }

  if (account === null) return <SignIn signedIn={setAccount} />
  if (!account) return (
    <main className="mx-auto max-w-lg p-5">
      {error ? <><Failure error={error} /><button className="btn-secondary mt-3" onClick={load}>Повторить</button></>
        : <p>Открываем кабинет…</p>}
    </main>
  )

  const { page, actionId } = route
  return (
    <div className="min-h-dvh lg:grid lg:grid-cols-[15rem_minmax(0,1fr)]">
      <aside className="border-b border-stone-200 bg-white p-4 sm:p-5 lg:min-h-dvh lg:border-r lg:border-b-0">
        <div className="flex items-start justify-between gap-3 lg:block">
          <div className="min-w-0">
            <a href="#today" className="text-2xl font-semibold tracking-tight text-green-950">Капусточка</a>
            <p className="mt-1 break-words text-sm text-stone-600">{account.farm_name}</p>
            {account.demo && <p className="mt-1 text-xs text-amber-900">Синтетические данные</p>}
          </div>
          <button className="btn-quiet lg:hidden" onClick={signOut}>Выйти</button>
        </div>
        <nav className="mt-5 flex flex-wrap gap-1 lg:grid" aria-label="Разделы кабинета">
          {Object.entries(pages).map(([id, label]) => (
            <a key={id} href={'#' + id} className="nav-link" aria-current={page === id ? 'page' : undefined}>{label}</a>
          ))}
        </nav>
        <button className="btn-quiet mt-5 hidden lg:inline-flex" onClick={signOut}>Выйти</button>
      </aside>

      <main className="mx-auto w-full max-w-5xl min-w-0 p-4 sm:p-8 lg:p-10">
        <Failure error={error} />
        {page === 'today' ? <Today demo={account.demo} />
          : page === 'chat' ? <Chat actionId={actionId} />
          : page === 'journal' ? <Journal />
          : page === 'sources' ? <DataSources demo={account.demo} />
          : <Records key={page} kind={page as Kind} />}
      </main>
    </div>
  )
}

const container = document.getElementById('root')
if (!container) throw new Error('Missing root element')
createRoot(container).render(<StrictMode><App /></StrictMode>)
