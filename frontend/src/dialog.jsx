import React, { useEffect, useId, useRef, useState } from 'react'

export function useModal() {
  const dialogRef = useRef(null)
  useEffect(() => {
    const dialog = dialogRef.current
    const opener = document.activeElement
    dialog.showModal()
    return () => {
      if (dialog.open) dialog.close()
      if (opener instanceof HTMLElement && opener.isConnected) opener.focus({ preventScroll: true })
    }
  }, [])
  return dialogRef
}

export function ConfirmDelete({ title, detail, onCancel, onConfirm }) {
  const dialogRef = useModal()
  const titleId = useId()
  const detailId = useId()
  return (
    <dialog ref={dialogRef} className="confirm-dialog" aria-labelledby={titleId} aria-describedby={detailId}
      onCancel={event => { event.preventDefault(); onCancel() }}>
      <h2 id={titleId}>{title}</h2>
      <p id={detailId}>{detail}</p>
      <div className="dialog-actions">
        <button type="button" className="quiet" autoFocus onClick={onCancel}>Hủy</button>
        <button type="button" className="stop" onClick={onConfirm}>Xóa vĩnh viễn</button>
      </div>
    </dialog>
  )
}

export function LinkBrowserDialog({ url, onClose }) {
  const dialogRef = useModal()
  const titleId = useId()
  const [copyStatus, setCopyStatus] = useState('')

  async function copy() {
    try {
      await navigator.clipboard.writeText(url)
      setCopyStatus('Đã sao chép liên kết.')
    } catch {
      setCopyStatus('Chọn và sao chép liên kết trong ô bên trên.')
    }
  }

  return (
    <dialog ref={dialogRef} className="confirm-dialog" aria-labelledby={titleId}
      onCancel={event => { event.preventDefault(); onClose() }}>
      <h2 id={titleId}>Dùng lịch sử local trên web</h2>
      <p>Liên kết chỉ dùng một lần trong 5 phút. Mở trên trình duyệt bạn muốn cấp quyền xem lịch sử và tệp local.</p>
      <input className="mt-3 w-full rounded-lg border border-chat-line bg-chat-bg p-2 text-sm text-chat-text"
        aria-label="Liên kết riêng" readOnly value={url} onFocus={event => event.currentTarget.select()} />
      {copyStatus && <p role="status" className="mt-2">{copyStatus}</p>}
      <div className="dialog-actions">
        <button type="button" className="quiet" autoFocus onClick={onClose}>Đóng</button>
        <button type="button" className="quiet" onClick={copy}>Sao chép</button>
        <a className="primary" href={url} target="_blank" rel="noopener noreferrer">Mở trên web</a>
      </div>
    </dialog>
  )
}
