import React, { useEffect, useId, useRef, useState } from 'react'
import { api, fileCompactUrl, fileRenderUrl, fileUrl } from './api'
import { ConfirmDelete, useModal } from './dialog'
import { Icon } from './icons'
import { PageTrigger } from './paging'
import { DownloadLink, IconButton, Notice } from './ui'

export function isPreviewImage(file) {
  return file.image || /\.(png|jpe?g|mpo|webp|gif|svg)$/i.test(file.path) ||
    ['image/png', 'image/jpeg', 'image/webp', 'image/gif', 'image/svg+xml'].includes(file.mime)
}

function imageDetailUrl(file) {
  return /\.svg$/i.test(file.path) ? fileRenderUrl(file.path) : file.imageSrc || fileUrl(file.path)
}

export function imagePreviewUrl(file) {
  return /\.svg$/i.test(file.path) ? null : fileCompactUrl(file.path)
}

function formatSize(bytes) {
  if (bytes < 1024) return `${bytes} B`
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`
}

function FileThumbnail({ file }) {
  const [failed, setFailed] = useState(false)
  const image = isPreviewImage(file)
  const source = image && imagePreviewUrl(file)
  return (
    <span className="file-type">
      <Icon name={image ? 'image' : 'document'} />
      {source && !failed && <img src={source} alt="" loading="lazy" decoding="async" onError={() => setFailed(true)} />}
    </span>
  )
}

function FilePreview({ file, titleId, onClose }) {
  const [imageFailed, setImageFailed] = useState(false)
  const [preview, setPreview] = useState(null)
  const [zoom, setZoom] = useState(1)
  const [imageSize, setImageSize] = useState(null)
  const imageRef = useRef(null)
  const image = isPreviewImage(file)
  const video = /\.(mp4|m4v|mov|webm|ogv)$/i.test(file.path)
  const html = /\.html?$/i.test(file.path)
  const { path } = file
  function changeZoom(amount) {
    if (zoom === 1 && amount > 0 && imageRef.current) {
      const { width, height } = imageRef.current.getBoundingClientRect()
      setImageSize({ width, height })
    }
    setZoom(current => Math.min(4, Math.max(1, current + amount)))
  }

  useEffect(() => {
    if (html || image || video) return
    const controller = new AbortController()
    api(`/files/preview?${new URLSearchParams({ path })}`, { signal: controller.signal })
      .then(result => {
        if (!controller.signal.aborted) setPreview(result)
      }).catch(failure => {
        if (!controller.signal.aborted) setPreview({ error: failure.message })
      })
    return () => controller.abort()
  }, [html, image, video, path, file.modified_at])

  return (
    <>
      <header className={`file-preview-heading${image && !imageFailed ? ' with-zoom' : ''}`}>
        <div className="min-w-0">
          <h2 id={titleId} className="truncate" title={file.name}>{file.name}</h2>
          <p className="file-meta">{[
            file.size != null && formatSize(file.size),
            file.modified_at && new Date(file.modified_at).toLocaleDateString('vi-VN'),
            file.mime,
          ].filter(Boolean).join(' · ')}</p>
        </div>
        {image && !imageFailed && (
        <div className="image-zoom-controls" role="group" aria-label="Thu phóng ảnh">
          <IconButton icon="zoomOut" label="Thu nhỏ" disabled={zoom <= 1}
            onClick={() => changeZoom(-0.25)} />
          <output aria-live="polite">{Math.round(zoom * 100)}%</output>
          <IconButton icon="zoomIn" label="Phóng to" disabled={zoom >= 4}
            onClick={() => changeZoom(0.25)} />
        </div>
        )}
        <DownloadLink href={file.downloadUrl || fileUrl(file.path, true)} label="Tải tệp đang xem" />
        <IconButton icon="close" label="Đóng bản xem trước" onClick={onClose} />
      </header>
      <div className="file-preview-content">
        {image ? (
          imageFailed ? <Notice icon="image" title="Không tải được ảnh" /> :
            <div className={zoom > 1 ? 'image-viewport zoomed' : 'image-viewport'}>
              <div className="image-zoom-surface" style={zoom > 1 && imageSize
                ? { width: imageSize.width * zoom, height: imageSize.height * zoom } : undefined}>
                <img ref={imageRef} className="file-preview-image" src={imageDetailUrl(file)} alt={file.name}
                  style={zoom > 1 && imageSize ? { width: imageSize.width, height: imageSize.height,
                    maxWidth: 'none', maxHeight: 'none', transform: `scale(${zoom})`, transformOrigin: 'top left', margin: 0 } : undefined}
                  decoding="async" onError={() => setImageFailed(true)} />
              </div>
            </div>
        ) : video ? (
          imageFailed ? <p className="file-preview-status">Trình duyệt không phát được video này. Bạn vẫn có thể tải tệp.</p> :
            <video className="file-preview-image" controls playsInline preload="metadata"
              src={fileUrl(path)} aria-label={file.name} onError={() => setImageFailed(true)} />
        ) : html ? (
          <iframe className="file-preview-html" src={fileRenderUrl(path)} title={`Xem trước ${file.name}`}
            sandbox="" referrerPolicy="no-referrer" />
        ) : preview?.error ? (
          <p className="file-preview-status">{preview.error}</p>
        ) : preview ? (
          <>
            <pre>{preview.text}</pre>
            {preview.truncated && <p className="file-preview-status">Chỉ hiển thị 32 KB đầu.</p>}
          </>
        ) : <p role="status" className="file-preview-status">Đang tải bản xem trước…</p>}
      </div>
    </>
  )
}

export function FilePreviewDialog({ file, onClose, className = '' }) {
  const dialog = useModal()
  const titleId = useId()
  return (
    <dialog ref={dialog} className={`file-preview-dialog ${className}`} aria-labelledby={titleId}
      onCancel={event => { event.preventDefault(); onClose() }}>
      <FilePreview key={file.path} file={file} titleId={titleId} onClose={onClose} />
    </dialog>
  )
}

export function FilesPage() {
  const [page, setPage] = useState(null)
  const [selectedPath, setSelectedPath] = useState(() => new URLSearchParams(window.location.search).get('path'))
  const [root, setRoot] = useState(() => selectedPath?.startsWith('output/') ? 'output' : 'input')
  const [error, setError] = useState('')
  const [pageError, setPageError] = useState('')
  const [detail, setDetail] = useState(null)
  const [loadingMore, setLoadingMore] = useState(false)
  const [deleting, setDeleting] = useState(null)
  const [confirmFile, setConfirmFile] = useState(null)
  const [revision, setRevision] = useState(0)
  const [wide, setWide] = useState(() => window.matchMedia('(min-width: 64rem)').matches)
  const catalogRequest = useRef(null)
  const selected = detail?.path === selectedPath ? detail.file : null

  useEffect(() => {
    const media = window.matchMedia('(min-width: 64rem)')
    function update(event) { setWide(event.matches) }
    media.addEventListener('change', update)
    return () => media.removeEventListener('change', update)
  }, [])

  useEffect(() => {
    const controller = new AbortController()
    catalogRequest.current = controller
    setPage(null)
    setPageError('')
    setLoadingMore(false)
    api(`/files?${new URLSearchParams({ root })}`, { signal: controller.signal }).then(result => {
      if (!controller.signal.aborted) setPage(result)
    }).catch(failure => {
      if (!controller.signal.aborted) setPageError(failure.message)
    })
    return () => {
      controller.abort()
      catalogRequest.current?.abort()
    }
  }, [root, revision])

  useEffect(() => {
    if (!selectedPath) return
    const controller = new AbortController()
    api(`/files/detail?${new URLSearchParams({ path: selectedPath })}`, { signal: controller.signal })
      .then(file => {
        if (!controller.signal.aborted) setDetail({ path: selectedPath, file })
      }).catch(failure => {
        if (!controller.signal.aborted) setDetail({ path: selectedPath, error: failure.message })
      })
    return () => controller.abort()
  }, [selectedPath, revision])

  async function loadMore() {
    if (!page?.next || loadingMore) return
    catalogRequest.current?.abort()
    const controller = new AbortController()
    catalogRequest.current = controller
    setLoadingMore(true)
    setPageError('')
    try {
      const result = await api(`/files?${new URLSearchParams({ root, ...page.next })}`, { signal: controller.signal })
      if (!controller.signal.aborted) {
        const paths = new Set(page.items.map(file => file.path))
        setPage({ ...result, items: [...page.items, ...result.items.filter(file => !paths.has(file.path))] })
      }
    } catch (failure) {
      if (!controller.signal.aborted) setPageError(failure.message)
    } finally {
      if (!controller.signal.aborted) setLoadingMore(false)
    }
  }

  function inspect(file) {
    if ((file?.path || null) === selectedPath) return
    setDetail(null)
    setSelectedPath(file?.path || null)
    const url = new URL(window.location.href)
    if (file) url.searchParams.set('path', file.path)
    else url.searchParams.delete('path')
    window.history.replaceState(null, '', url)
  }

  function refresh() {
    setError('')
    setRevision(current => current + 1)
  }

  async function remove(file) {
    if (deleting) return
    setConfirmFile(null)
    setDeleting(file.path)
    setError('')
    try {
      await api(`/files?${new URLSearchParams({ path: file.path })}`, { method: 'DELETE' })
      if (selectedPath === file.path) inspect(null)
      refresh()
    } catch (failure) {
      setError(failure.message)
    } finally {
      setDeleting(null)
    }
  }

  return (
    <main className="file-manager">
      <header className="file-toolbar">
        <div className="file-header">
          <a className="icon-button" href="./" aria-label="Về ChatBox" title="Về ChatBox"><Icon name="back" /></a>
          <h1>Quản lý tệp</h1>
          <IconButton icon="refresh" label="Làm mới" onClick={refresh} disabled={!!deleting} />
        </div>
        <nav className="file-tabs" aria-label="Thư mục">
          {Object.entries({ input: 'Tệp gửi lên', output: 'Tệp kết quả' }).map(([key, label]) => (
            <button key={key} type="button" className="quiet"
              aria-pressed={key === root} disabled={!!deleting} onClick={() => { setRoot(key); inspect(null) }}>
              {label}{key === root && page && <span className="file-count">{page.total}</span>}
            </button>
          ))}
        </nav>
      </header>
      <div className="file-manager-body">
        {error && <p role="alert" className="inline-error">{error}</p>}
        {!wide && selectedPath && !detail && <p role="status" className="muted">Đang tải chi tiết…</p>}
        {detail?.path === selectedPath && detail?.error && <p role="alert" className="inline-error">{detail.error}</p>}
        <div className="file-manager-grid">
          <section className="file-catalog" aria-label={root === 'input' ? 'Tệp gửi lên' : 'Tệp kết quả'}>
            {!page && !pageError && <p role="status" className="p-4 text-sm text-chat-muted">Đang tải danh sách…</p>}
            {!page && pageError && <PageTrigger error={pageError} onLoad={refresh} />}
            {page?.items.length === 0 && <Notice icon="folder" title="Thư mục chưa có tệp" />}
            <ul className="file-list">
              {page?.items.map(file => (
                <li key={file.path} className={selectedPath === file.path ? 'file-row selected' : 'file-row'}>
                  <button type="button" className="file-select" aria-pressed={selectedPath === file.path}
                    onClick={() => inspect(file)} title={file.name}>
                    <FileThumbnail file={file} />
                    <span className="min-w-0">
                      <strong className="block truncate">{file.name}</strong>
                      <span className="block text-xs text-chat-muted">{formatSize(file.size)}</span>
                    </span>
                  </button>
                  <DownloadLink href={fileUrl(file.path, true)} label={`Tải ${file.name}`} />
                  <IconButton icon="trash" className="delete-icon" label={`Xóa ${file.name}`}
                    onClick={() => setConfirmFile(file)} disabled={!!deleting} aria-busy={deleting === file.path} />
                </li>
              ))}
            </ul>
            {page?.next && <PageTrigger loading={loadingMore} error={pageError} onLoad={loadMore} />}
          </section>
          {wide && (
            <section className="file-details" aria-label="Xem trước tệp">
              {selected ? <FilePreview key={selected.path} file={selected} onClose={() => inspect(null)} /> : (
                <Notice icon="document" title="Xem trước tệp">
                  {selectedPath && !detail ? 'Đang tải chi tiết…' : 'Chọn một tệp để xem nội dung.'}
                </Notice>
              )}
            </section>
          )}
        </div>
      </div>
      {!wide && selected && <FilePreviewDialog file={selected} onClose={() => inspect(null)} />}
      {confirmFile && (
        <ConfirmDelete title="Xóa tệp" detail={`Tệp “${confirmFile.name}” sẽ bị xóa.`}
          onCancel={() => setConfirmFile(null)} onConfirm={() => void remove(confirmFile)} />
      )}
    </main>
  )
}
