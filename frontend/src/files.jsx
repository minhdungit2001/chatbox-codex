import React, { useEffect, useId, useRef, useState } from 'react'
import { api, fileCompactUrl, filePreviewUrl, fileRenderUrl, fileUrl, imageDetailContentUrl } from './api'
import { ConfirmDelete } from './dialog'
import { Icon } from './icons'
import { PageTrigger } from './paging'
import { IconButton, Notice } from './ui'

export function isPreviewImage(file) {
  return file.image || /\.(png|jpe?g|mpo|webp|gif|svg|tiff?)$/i.test(file.path) || file.mime?.startsWith('image/')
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

function DetailBackLink({ backUrl, text = false }) {
  function goBack(event) {
    if (event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey ||
        !document.referrer || history.length < 2) return
    const previous = new URL(document.referrer)
    const target = new URL(backUrl)
    target.hash = ''
    if (previous.href === target.href) {
      event.preventDefault()
      history.back()
    }
  }

  return <a className={text ? 'quiet' : 'icon-button'} href={backUrl} aria-label="Quay lại" onClick={goBack}>
    {text ? 'Quay lại' : <Icon name="back" />}
  </a>
}

function FilePreview({ file, titleId, backUrl }) {
  const [videoFailed, setVideoFailed] = useState(false)
  const [preview, setPreview] = useState(null)
  const video = /\.(mp4|m4v|mov|webm|ogv)$/i.test(file.path)
  const html = /\.html?$/i.test(file.path)
  const { path } = file

  useEffect(() => {
    if (html || video) return
    const controller = new AbortController()
    api(`/files/preview?${new URLSearchParams({ path })}`, { signal: controller.signal })
      .then(result => {
        if (!controller.signal.aborted) setPreview(result)
      }).catch(failure => {
        if (!controller.signal.aborted) setPreview({ error: failure.message })
      })
    return () => controller.abort()
  }, [html, video, path, file.modified_at])

  return (
    <>
      <header className="file-preview-heading file-preview-actions">
        <div className="min-w-0">
          <h2 id={titleId} className="truncate" title={file.name}>{file.name}</h2>
          <p className="file-meta">{[
            file.size != null && formatSize(file.size),
            file.modified_at && new Date(file.modified_at).toLocaleDateString('vi-VN'),
            file.mime,
          ].filter(Boolean).join(' · ')}</p>
        </div>
        <a className="quiet" href={fileUrl(path, true)}>Tải tệp</a>
        <DetailBackLink backUrl={backUrl} />
      </header>
      <div className="file-preview-content">
        {video ? (
          videoFailed ? <p className="file-preview-status">Trình duyệt không phát được video này.</p> :
            <video className="file-preview-image" controls playsInline preload="metadata"
              src={fileUrl(path)} aria-label={file.name} onError={() => setVideoFailed(true)} />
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

function ImageDetail({ file, backUrl }) {
  const [failed, setFailed] = useState(false)
  return (
    <main>
      <header className="file-preview-heading">
        <h2 className="truncate" title={file.name}>{file.name}</h2>
        <DetailBackLink backUrl={backUrl} />
      </header>
      {failed ? <p role="alert" className="file-preview-status">Trình duyệt không hiển thị được ảnh gốc này.</p> : (
        <img className="raw-image-fit" src={imageDetailContentUrl(file.path)} alt={file.name}
          decoding="async" onError={() => setFailed(true)} />
      )}
    </main>
  )
}

function detailReturnUrl(path, from) {
  const files = new URL('files', document.baseURI)
  const home = new URL('./', files)
  if (from?.startsWith('/')) {
    try {
      const previous = new URL(from, home)
      if (previous.origin === home.origin && (
        previous.pathname === home.pathname ||
        (previous.pathname === files.pathname && !previous.searchParams.has('path'))
      )) return previous.href
    } catch {
      // A direct or invalid detail URL uses the file catalog.
    }
  }
  files.searchParams.set('root', path.startsWith('output/') ? 'output' : 'input')
  return files.href
}

function FileDetailPage({ path, from }) {
  const [detail, setDetail] = useState(null)
  const titleId = useId()
  const backUrl = detailReturnUrl(path, from)

  useEffect(() => {
    const controller = new AbortController()
    api(`/files/detail?${new URLSearchParams({ path })}`, { signal: controller.signal })
      .then(file => {
        if (!controller.signal.aborted) setDetail({ file })
      }).catch(failure => {
        if (!controller.signal.aborted) setDetail({ error: failure.message })
      })
    return () => controller.abort()
  }, [path])

  if (detail?.file && isPreviewImage(detail.file)) {
    return <ImageDetail key={path} file={detail.file} backUrl={backUrl} />
  }

  return (
    <main>
      {detail?.file ? <FilePreview file={detail.file} titleId={titleId} backUrl={backUrl} /> : (
        <div className="p-3">
          <DetailBackLink backUrl={backUrl} text />
          {detail?.error ? <p role="alert" className="inline-error">{detail.error}</p>
            : <p role="status" className="muted">Đang tải chi tiết…</p>}
        </div>
      )}
    </main>
  )
}

export function FilesPage() {
  const query = new URLSearchParams(window.location.search)
  const path = query.get('path')
  return path ? <FileDetailPage path={path} from={query.get('from')} /> : <FileCatalog initialRoot={query.get('root')} />
}

function FileCatalog({ initialRoot }) {
  const [page, setPage] = useState(null)
  const [root, setRoot] = useState(initialRoot === 'output' ? 'output' : 'input')
  const [error, setError] = useState('')
  const [pageError, setPageError] = useState('')
  const [loadingMore, setLoadingMore] = useState(false)
  const [deleting, setDeleting] = useState(null)
  const [confirmFile, setConfirmFile] = useState(null)
  const [revision, setRevision] = useState(0)
  const catalogRequest = useRef(null)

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

  function selectRoot(nextRoot) {
    setRoot(nextRoot)
    const url = new URL(window.location.href)
    url.searchParams.set('root', nextRoot)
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
          <nav className="file-tabs" aria-label="Thư mục">
            {Object.entries({ input: 'Tệp gửi lên', output: 'Tệp kết quả' }).map(([key, label]) => (
              <button key={key} type="button" className="quiet"
                aria-pressed={key === root} disabled={!!deleting} onClick={() => selectRoot(key)}>
                <span>{label}</span>
                {key === root && page && (
                  <span className="file-count" title={`Đang hiển thị ${page.items.length}/${page.total} tệp`}>
                    {page.items.length}
                  </span>
                )}
              </button>
            ))}
          </nav>
        </div>
      </header>
      <div className="file-manager-body">
        {error && <p role="alert" className="inline-error">{error}</p>}
        <div className="file-manager-grid">
          <section className="file-catalog" aria-label={root === 'input' ? 'Tệp gửi lên' : 'Tệp kết quả'}>
            {!page && !pageError && <p role="status" className="p-4 text-sm text-chat-muted">Đang tải danh sách…</p>}
            {!page && pageError && <PageTrigger error={pageError} onLoad={refresh} />}
            {page?.items.length === 0 && <Notice icon="folder" title="Thư mục chưa có tệp" />}
            <ul className="file-list">
              {page?.items.map(file => (
                <li key={file.path} className="file-row">
                  <a className="file-select" href={filePreviewUrl(file.path)} referrerPolicy="same-origin"
                    target={isPreviewImage(file) ? undefined : '_blank'} rel="noopener" title={file.name}>
                    <FileThumbnail file={file} />
                    <span className="file-summary">
                      <span className="truncate">{file.name}</span>
                      <span className="file-size">{formatSize(file.size)}</span>
                    </span>
                  </a>
                  <IconButton icon="trash" className="delete-icon" label={`Xóa ${file.name}`}
                    onClick={() => setConfirmFile(file)} disabled={!!deleting} aria-busy={deleting === file.path} />
                </li>
              ))}
            </ul>
            {page?.next && <PageTrigger loading={loadingMore} error={pageError} onLoad={loadMore} />}
          </section>
        </div>
      </div>
      {confirmFile && (
        <ConfirmDelete title="Xóa tệp" detail={`Tệp “${confirmFile.name}” sẽ bị xóa.`}
          onCancel={() => setConfirmFile(null)} onConfirm={() => void remove(confirmFile)} />
      )}
    </main>
  )
}
