import { useEffect, useId, useRef } from 'react'
import type { ReactNode } from 'react'
import { Icon } from './icons'
import type { IconName } from './icons'

export function PageHeader({ title, icon, children, actions }: {
  title: string; icon: IconName; children?: ReactNode; actions?: ReactNode;
}) {
  return (
    <header className="workspace-heading">
      <div className="workspace-heading-copy">
        <h1><span className="workspace-icon"><Icon name={icon} /></span>{title}</h1>
        {children && <p>{children}</p>}
      </div>
      {actions && <div className="workspace-heading-actions">{actions}</div>}
    </header>
  )
}

export function EmptyState({ icon, title, children, action }: {
  icon: IconName; title: string; children: ReactNode; action?: ReactNode;
}) {
  return (
    <div className="workspace-empty">
      <span className="workspace-icon"><Icon name={icon} /></span>
      <div><h2>{title}</h2><p>{children}</p></div>
      {action}
    </div>
  )
}

export function Failure({ error }: { error: string }) {
  return error ? <p className="rounded-lg bg-red-50 px-3 py-2 text-sm text-red-800" role="alert">{error}</p> : null
}

export function Modal({
  title,
  children,
  close,
  busy = false,
}: {
  title: string
  children: ReactNode
  close: () => void
  busy?: boolean
}) {
  const ref = useRef<HTMLDialogElement>(null)
  const titleId = useId()
  useEffect(() => {
    const dialog = ref.current
    dialog?.showModal()
    return () => dialog?.close()
  }, [])
  return (
    <dialog
      ref={ref}
      aria-labelledby={titleId}
      className="workspace-dialog"
      onCancel={(event) => {
        event.preventDefault()
        if (!busy) close()
      }}
    >
      <header className="workspace-dialog-heading">
        <h2 id={titleId}>{title}</h2>
        <button type="button" className="workspace-icon-button" aria-label="Закрыть окно" disabled={busy} onClick={close}>
          <Icon name="close" />
        </button>
      </header>
      <div className="workspace-dialog-body">{children}</div>
    </dialog>
  )
}
