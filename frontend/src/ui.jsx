import React, { forwardRef, useId, useRef, useState } from 'react'
import { Icon } from './icons'

export const IconButton = forwardRef(function IconButton({ icon, label, className = '', ...props }, ref) {
  return (
    <button ref={ref} type="button" className={`icon-button ${className}`} aria-label={label} title={label} {...props}>
      <Icon name={icon} />
    </button>
  )
})

export function DownloadLink({ href, label, className = '' }) {
  return (
    <a href={href} className={`icon-button ${className}`} aria-label={label} title={label}>
      <Icon name="download" />
    </a>
  )
}

export function SelectField({ label, icon, options, value, onChange, disabled, placeholder }) {
  const selectedLabel = options.find(option => option.value === value)?.label
  const [open, setOpen] = useState(false)
  const trigger = useRef(null)
  const headingId = useId()
  const groupId = useId()

  function close() {
    setOpen(false)
    requestAnimationFrame(() => trigger.current?.focus({ preventScroll: true }))
  }

  return (
    <div className="select-field">
      <button ref={trigger} type="button" className="select-field-display" aria-label={label}
        aria-haspopup="dialog" aria-expanded={open} disabled={disabled} onClick={() => setOpen(true)}>
        {icon && <span className="select-field-icon"><Icon name={icon} className="size-4" /></span>}
        <span className="min-w-0">
          <span className="select-field-label">{label}</span>
          <span className="select-field-value">{selectedLabel ?? placeholder}</span>
        </span>
        <Icon name="chevron" className="size-4 shrink-0 text-chat-muted" />
      </button>
      {open && <SelectDialog label={label} headingId={headingId} groupId={groupId}
        options={options} value={value} onChange={onChange} onClose={close} />}
    </div>
  )
}

function SelectDialog({ label, headingId, groupId, options, value, onChange, onClose }) {
  const dialog = useRef(null)
  React.useEffect(() => {
    dialog.current.showModal()
    return () => { if (dialog.current?.open) dialog.current.close() }
  }, [])

  return (
    <dialog ref={dialog} className="select-dialog" aria-labelledby={headingId}
      onCancel={event => { event.preventDefault(); onClose() }}
      onClick={event => { if (event.target === dialog.current) onClose() }}>
      <header className="select-dialog-header">
        <h2 id={headingId}>Chọn {label}</h2>
        <IconButton icon="close" label="Đóng" onClick={onClose} />
      </header>
      <ul className="select-options">
        {options.map(option => (
          <li key={option.value}>
            <label className="select-option">
              <input type="radio" name={groupId} value={option.value} checked={option.value === value}
                autoFocus={option.value === value}
                onChange={() => { onChange(option.value); onClose() }} />
              <span>{option.label}</span>
              <Icon name="check" className="select-check size-4" />
            </label>
          </li>
        ))}
      </ul>
    </dialog>
  )
}
export function BrandMark({ className = '' }) {
  return <span className={`brand-mark ${className}`}><Icon name="logo" /></span>
}

export function Notice({ icon, title, children }) {
  return (
    <div className="notice">
      <span className="notice-icon"><Icon name={icon} /></span>
      <div>
        <p className="font-semibold text-chat-text">{title}</p>
        {children && <p className="mt-1 text-sm text-chat-muted">{children}</p>}
      </div>
    </div>
  )
}
