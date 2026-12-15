import React, { useEffect, useLayoutEffect, useRef, useState } from 'react'
import { createRoot } from 'react-dom/client'
import models from '../../backend/chatbox/models.json'
import { api, apiUrl, filePreviewUrl, imageDetailContentUrl } from './api'
import { ConfirmDelete, EditRegionDialog, ExpandImageDialog, LinkBrowserDialog } from './dialog'
import { FilesPage, imagePreviewUrl, isPreviewImage } from './files'
import { Icon } from './icons'
import { PageTrigger, useOlderPages } from './paging'
import { BrandMark, IconButton, SelectField } from './ui'
import './styles.css'

const readiness = {
  checking: 'Đang kiểm tra Codex',
  ready: 'Codex sẵn sàng',
  auth: 'Codex chưa sẵn sàng · thiếu xác thực',
  offline: 'Chưa kết nối được Codex',
  sandbox: 'Sandbox chưa sẵn sàng',
}

const suggestions = [
  { icon: 'terminal', title: 'Giải thích mã', prompt: 'Giúp tôi giải thích đoạn mã sau:\n' },
  { icon: 'document', title: 'Tóm tắt tài liệu', prompt: 'Tóm tắt nội dung chính của tài liệu tôi đính kèm.' },
  { icon: 'image', title: 'Phân tích hình ảnh', prompt: 'Mô tả các chi tiết chính trong ảnh tôi đính kèm.' },
]

const agents = [
  { value: 'default', label: 'Trợ lý' },
  { value: 'interview', label: 'Interview' },
  { value: 'editor', label: 'Editor' },
  { value: 'teacher', label: 'English Teacher' },
]

function ImagePreview({ src, alt, onLoad, onError, href, action }) {
  const image = <img src={src} alt={alt} title={alt} loading="lazy" decoding="async" onLoad={onLoad} onError={onError} />
  return <div className="image-preview">
    {href ? <a href={href} referrerPolicy="same-origin" aria-label={`Xem ảnh ${alt}`}>{image}</a> : image}
    {action}
  </div>
}

function PendingAttachment({ file, disabled, onRemove, regionActions, showName }) {
  const [preview, setPreview] = useState(null)
  useEffect(() => {
    if (!isPreviewImage({ path: file.name, mime: file.type })) {
      setPreview(null)
      return
    }
    const url = URL.createObjectURL(file)
    setPreview(url)
    return () => URL.revokeObjectURL(url)
  }, [file])

  return (
    <li className={preview ? 'pending-image' : undefined}>
      {preview ? (
        <ImagePreview src={preview} alt={file.name} onError={() => setPreview(null)}
          action={<IconButton icon="close" label={`Bỏ tệp ${file.name}`} disabled={disabled} onClick={onRemove} />} />
      ) : (
        <>
          <Icon name="document" className="size-4 shrink-0 text-chat-accent" />
          <span className="min-w-0 truncate" title={file.name}>{file.name}</span>
        </>
      )}
      {preview && showName && <span className="reference-details" title={file.name}>{file.name}</span>}
      {!preview && <IconButton icon="close" label={`Bỏ tệp ${file.name}`} disabled={disabled} onClick={onRemove} />}
      {regionActions}
    </li>
  )
}

function isRegionTarget(target) {
  return ['image/png', 'image/jpeg', 'image/webp'].includes(target.mime || target.type)
    || /\.(png|jpe?g|jpe|jfif|webp)$/i.test(target.name || target.path)
}

function Composer({ text, setText, inputRef, disabled, busy, canStop, model, onModelChange, agent, onAgentChange,
  reference, onClearReference, onSend, onStop }) {
  const [files, setFiles] = useState([])
  const [fileError, setFileError] = useState('')
  const [submitting, setSubmitting] = useState(false)
  const [editDialog, setEditDialog] = useState(null)
  const [imageEdits, setImageEdits] = useState([])
  const [baseImage, setBaseImage] = useState(null)
  const [fileHover, setFileHover] = useState(false)
  const dragDepth = useRef(0)
  const picker = useRef(null)
  const submittingRef = useRef(false)
  const activeEdits = agent === 'editor'
    ? imageEdits.filter(edit => edit.target === reference || files.includes(edit.target)) : []
  const expansion = activeEdits.find(edit => edit.layout)
  const base = agent === 'editor'
    ? reference || expansion?.target || (files.includes(baseImage) ? baseImage : activeEdits[0]?.target) : null
  const baseEdit = activeEdits.find(edit => edit.target === base)
  const donorEdits = activeEdits.filter(edit => edit.target !== base)
  const canSend = text.trim() || (!donorEdits.length && (baseEdit?.layout || (files.length && !baseEdit?.blob)))
  const multipleImages = files.filter(isRegionTarget).length + Number(!!reference) > 1

  function saveEdit(edit) {
    setImageEdits(current => {
      const previous = current.findIndex(item => item.target === edit.target)
      return previous < 0 ? [...current, edit] : current.map(item => item.target === edit.target ? edit : item)
    })
    setEditDialog(null)
  }

  function removeEdit(target) {
    setImageEdits(current => current.filter(edit => edit.target !== target))
  }

  function regionActions(target) {
    if (agent !== 'editor' || !isRegionTarget(target)) return null
    const selected = activeEdits.find(edit => edit.target === target)
    const canExpand = (!reference || reference === target) && (!expansion || expansion.target === target)
    return (
      <div className="attachment-region-actions">
        <IconButton icon="brush" label={selected?.blob ? 'Sửa vùng đã tô' : 'Tô vùng sửa'}
          aria-pressed={!!selected?.blob} disabled={busy || submitting}
          onClick={() => setEditDialog({ target, mode: 'region' })} />
        {canExpand && <IconButton icon="expand" label={selected?.layout ? 'Sửa khung mở rộng' : 'Mở rộng ảnh'}
          aria-pressed={!!selected?.layout} disabled={busy || submitting}
          onClick={() => setEditDialog({ target, mode: 'expand' })} />}
        {multipleImages && !reference && !expansion && <IconButton icon="target" label="Chọn làm ảnh nền"
          aria-pressed={base === target} disabled={busy || submitting}
          onClick={() => setBaseImage(baseImage === target ? null : target)} />}
        {selected && <IconButton icon="close" label="Bỏ thiết lập chỉnh ảnh" disabled={busy || submitting}
          onClick={() => removeEdit(target)} />}
        {multipleImages && (base === target || selected?.blob) &&
          <small className="attachment-region-role">{base === target ? 'Ảnh nền' : 'Vùng lấy từ ảnh này'}</small>}
      </div>
    )
  }

  function attach(added) {
    const next = [...files, ...added]
    if (next.length > 4) {
      setFileError('Mỗi tin nhắn chỉ gửi tối đa 4 tệp.')
      return
    }
    const oversized = added.find(file => file.size > 1024 ** 3)
    if (oversized) {
      setFileError(`«${oversized.name}» vượt quá giới hạn 1 GB.`)
      return
    }
    setFiles(next)
    setFileError('')
  }

  async function send() {
    if (disabled || busy || submittingRef.current || !canSend) return
    submittingRef.current = true
    setSubmitting(true)
    try {
      if (await onSend(text, files, agent, agent === 'editor' ? base : null, baseEdit, donorEdits)) {
        setText('')
        setFiles([])
        setFileError('')
        setImageEdits([])
        setBaseImage(null)
        onClearReference(reference)
      }
    } finally {
      submittingRef.current = false
      setSubmitting(false)
    }
  }

  return (
    <>
      <form className={fileHover ? 'composer file-hover' : 'composer'}
        onSubmit={event => { event.preventDefault(); void send() }}
        onDragEnter={event => {
          if (!event.dataTransfer.types.includes('Files')) return
          event.preventDefault()
          dragDepth.current += 1
          if (!submittingRef.current) setFileHover(true)
        }}
        onDragOver={event => {
          if (!event.dataTransfer.types.includes('Files')) return
          event.preventDefault()
          event.dataTransfer.dropEffect = submittingRef.current ? 'none' : 'copy'
        }}
        onDragLeave={() => {
          dragDepth.current = Math.max(0, dragDepth.current - 1)
          if (!dragDepth.current) setFileHover(false)
        }}
        onDrop={event => {
          if (!event.dataTransfer.types.includes('Files')) return
          event.preventDefault()
          dragDepth.current = 0
          setFileHover(false)
          const dropped = [...event.dataTransfer.files]
          if (!submittingRef.current && dropped.length) attach(dropped)
        }}>
        {fileHover && <div className="composer-drop-hint" aria-hidden="true">Thả tệp để đính kèm</div>}
        {(reference || files.length > 0) && (
          <ul className="attachments">
            {reference && (
              <li className="reference-attachment">
                <ImagePreview src={imagePreviewUrl(reference)} alt={reference.name}
                  action={<IconButton icon="close" label="Bỏ ảnh nguồn" disabled={submitting}
                    onClick={() => { removeEdit(reference); onClearReference(reference) }} />} />
                <span className="reference-details" title={reference.name}>{reference.name}</span>
                {regionActions(reference)}
              </li>
            )}
            {files.map((file, index) => (
              <PendingAttachment key={`${file.name}-${index}`} file={file} disabled={submitting}
                regionActions={regionActions(file)}
                showName={agent === 'editor' && multipleImages}
                onRemove={() => {
                  removeEdit(file)
                  if (baseImage === file) setBaseImage(null)
                  setFiles(current => current.filter((_, i) => i !== index))
                }} />
            ))}
          </ul>
        )}
        <textarea
          ref={inputRef}
          rows={2}
          aria-label="Tin nhắn cho Codex"
          placeholder={donorEdits.length ? 'Mô tả cách ghép các vùng đã tô…'
            : baseEdit?.layout ? 'Mô tả phần ảnh cần tạo thêm (tùy chọn)…'
            : base ? 'Mô tả thay đổi bạn muốn thực hiện…' : 'Nhắn cho Codex…'}
          maxLength={30000}
          value={text}
          readOnly={submitting}
          onChange={event => setText(event.target.value)}
          onPaste={event => {
            const pasted = [...event.clipboardData.files].filter(file => /^(image|video)\//.test(file.type))
            if (pasted.length && !submitting) {
              event.preventDefault()
              attach(pasted)
            }
          }}
          onKeyDown={event => {
            if (event.key === 'Enter' && !event.shiftKey && !event.nativeEvent.isComposing) {
              event.preventDefault()
              void send()
            }
          }}
        />
        {fileError && <p role="alert" className="inline-error">{fileError}</p>}
        <div className="composer-actions">
          <input type="file" hidden multiple ref={picker}
            onChange={event => {
              attach([...event.target.files])
              event.target.value = ''
            }} />
          <IconButton icon="clip" label="Đính kèm tệp" onClick={() => picker.current.click()} disabled={submitting} />
          <SelectField label="Agent" value={agent} disabled={busy || submitting || !!reference} options={agents}
            onChange={onAgentChange} />
          {agent !== 'editor' && (
            <SelectField label="Model" icon="chip" value={model} onChange={onModelChange}
              options={models} disabled={busy || submitting} />
          )}
          {canStop ? (
            <IconButton icon="stop" label="Dừng" className="stop composer-submit" onClick={onStop} />
          ) : (
            <IconButton type="submit" icon="send" className="primary composer-submit"
              label={submitting ? 'Đang gửi…' : 'Gửi tin nhắn'} aria-busy={submitting}
              disabled={disabled || busy || submitting || !canSend} />
          )}
        </div>
      </form>
      {editDialog?.mode === 'region' && <EditRegionDialog target={editDialog.target}
        initialMask={activeEdits.find(edit => edit.target === editDialog.target)?.blob}
        onClose={() => setEditDialog(null)} onSave={blob => saveEdit({ target: editDialog.target, blob })} />}
      {editDialog?.mode === 'expand' && <ExpandImageDialog target={editDialog.target}
        initialLayout={activeEdits.find(edit => edit.target === editDialog.target)?.layout}
        onClose={() => setEditDialog(null)} onSave={layout => saveEdit({ target: editDialog.target, layout })} />}
    </>
  )
}

function replyLinks(text, sessionId) {
  const results = []
  const links = /\[([^\]\n]+)\]\(\/?runtime-data\/([^\n)]+)\)/g
  for (const match of text.matchAll(links)) {
    let path
    try { path = decodeURIComponent(match[2]) } catch { continue }
    if (!path.includes('/')) path = `output/legacy/${path}`
    if (!path.startsWith(`output/${sessionId}/`) && !path.startsWith('output/legacy/')) continue
    if (path.includes('\\') || path.split('/').some(segment => !segment || segment === '.' || segment === '..')) continue
    results.push({ path, label: match[1], start: match.index, end: match.index + match[0].length })
  }
  return results
}

function ReplyText({ text, links }) {
  const parts = []
  let offset = 0
  for (const link of links) {
    parts.push(text.slice(offset, link.start))
    parts.push(
      <a key={link.start} href={filePreviewUrl(link.path)} referrerPolicy="same-origin"
        target={isPreviewImage({ path: link.path }) ? undefined : '_blank'} rel="noopener">{link.label}</a>,
    )
    offset = link.end
  }
  parts.push(text.slice(offset))
  return <div className="message-text">{parts}</div>
}

function ChatFile({ file, onImageLoad, onEditImage }) {
  const [imageFailed, setImageFailed] = useState(false)
  const image = isPreviewImage(file)
  const thumbnail = image && !/\.svg$/i.test(file.path) && imageDetailContentUrl(file.path)
  const detailUrl = filePreviewUrl(file.path)
  return (
    <figure className={`chat-file ${image ? 'chat-file-image' : ''}`}>
      {thumbnail && !imageFailed && (
        <ImagePreview src={thumbnail} alt={file.name} href={detailUrl}
          onLoad={onImageLoad} onError={() => setImageFailed(true)}
          action={onEditImage && (!file.editor_rejected_attempt || file.editor_composite
            || /^anh-(ghep|sua-mep)-lan-\d+(?:-\d+)?\.png$/i.test(file.name)) && <IconButton icon="edit" className="chat-file-edit"
            label={`Chỉnh sửa ảnh ${file.name}`} onClick={() => onEditImage(file)} />} />
      )}
      <figcaption className="chat-file-actions">
        <div className="chat-file-heading">
          <a className="chat-file-name" href={detailUrl} referrerPolicy="same-origin"
            target={image ? undefined : '_blank'} rel="noopener" title={file.name}>
            {(!thumbnail || imageFailed) && <Icon name={image ? 'image' : 'document'} className="size-4 shrink-0" />}
            <span className="truncate">{file.name}</span>
          </a>
          {file.editor_rejected_attempt && <span className="chat-file-rejected"
            title={`Chưa đạt · Lần ${file.editor_rejected_attempt}`}>Chưa đạt · Lần {file.editor_rejected_attempt}</span>}
        </div>
        {file.image_notes?.length > 0 && (
          <div className="chat-file-notes" role="note" aria-label="Lưu ý về kết quả">
            {file.image_notes.map(note => <p key={note}>{note}</p>)}
          </div>
        )}
      </figcaption>
    </figure>
  )
}

function TurnReply({ turn, sessionId, onImageLoad, onEditImage }) {
  const links = new Map()
  const outputs = new Map()
  const renamed = new Map()
  for (const item of turn.items) {
    if (item.type === 'message') links.set(item.id, replyLinks(item.text, sessionId))
    if (item.type === 'output') {
      outputs.set(item.path, item)
      if (item.source_path) renamed.set(item.source_path, item.path)
    }
  }
  for (const messageLinks of links.values()) {
    for (const link of messageLinks) link.path = renamed.get(link.path) || link.path
  }
  if (turn.status === 'completed') {
    for (const messageLinks of links.values()) {
      for (const link of messageLinks) {
        if (isPreviewImage(link) && !outputs.has(link.path)) {
          outputs.set(link.path, { path: link.path, name: link.path.split('/').at(-1), image: true })
        }
      }
    }
  }
  const entries = []
  let pending = []
  function flushActivities() {
    if (pending.length >= 3) {
      entries.push({ type: 'group', id: pending[0].id, items: pending })
    } else {
      entries.push(...pending)
    }
    pending = []
  }
  for (const item of turn.items) {
    if (item.editor_stage) {
      flushActivities()
      entries.push(item)
    } else if (item.type === 'command' || item.type === 'fileChange' || (item.type !== 'message' && item.type !== 'output')) {
      pending.push(item)
    } else {
      flushActivities()
      if (item.type === 'message') entries.push(item)
    }
  }
  flushActivities()

  return (
    <div className="reply">
      <span className="speaker"><BrandMark />Codex</span>
      {entries.map(item => (
        item.type === 'message' ? (
          <ReplyText key={item.id} text={item.text} links={links.get(item.id)} />
        ) : item.type === 'group' ? (
          <ActivityGroup key={item.id} items={item.items} />
        ) : (
          <Activity key={item.id} item={item} />
        )
      ))}
      {outputs.size > 0 && <div className="flex min-w-0 flex-wrap items-start gap-3">
        {[...outputs.values()].map(file => <ChatFile key={file.path} file={file}
          onImageLoad={onImageLoad} onEditImage={onEditImage} />)}
      </div>}
      {turn.status === 'running' && <span className="muted" role="status">Đang xử lý…</span>}
      {turn.status === 'interrupted' && <span className="muted">Tác vụ đã dừng.</span>}
      {turn.status === 'failed' && <span className="inline-error">{turn.error || 'Tác vụ gặp lỗi.'}</span>}
    </div>
  )
}

const toolLabels = {
  'Tìm kiếm web': 'Web search',
  'Xem ảnh': 'Image view',
  'Tạo ảnh': 'Image generation',
}

function activityTitle(item) {
  if (item.tool) return Object.hasOwn(toolLabels, item.tool) ? toolLabels[item.tool] : item.tool
  if (item.type === 'command') return 'Shell command'
  if (item.type === 'file' || item.type === 'fileChange') return 'File edit'
  return 'Tool call'
}

function Activity({ item }) {
  const status = {
    inProgress: { icon: 'progress', label: 'Running' },
    completed: { icon: 'check', label: 'Completed' },
    failed: { icon: 'close', label: 'Failed' },
    declined: { icon: 'close', label: 'Declined' },
  }[item.status]
  const title = activityTitle(item)
  const icon = item.type === 'file' || item.type === 'fileChange' ? 'document' : item.type === 'command' ? 'terminal' : 'chip'
  const hasDetails = Boolean(item.text)
  const Container = hasDetails ? 'details' : 'div'
  const Header = hasDetails ? 'summary' : 'div'
  return (
    <Container className="activity">
      <Header className="activity-heading">
        <span className="activity-icon"><Icon name={icon} className="size-3.5" /></span>
        <span className="activity-title">
          <span className="truncate" title={title}>{title}</span>
          {item.purpose && <span className="activity-purpose" title={item.purpose}>{item.purpose}</span>}
        </span>
        {status ? (
          <span className={`activity-status ${item.status}`} role="img" aria-label={status.label} title={status.label}>
            <Icon name={status.icon} className="size-3.5" />
          </span>
        ) : <span className="activity-unknown">{item.status}</span>}
      </Header>
      {hasDetails && <pre tabIndex={0}>{item.text}</pre>}
    </Container>
  )
}

function ActivityGroup({ items }) {
  const failed = items.some(item => item.status === 'failed' || item.status === 'declined')
  const running = items.some(item => item.status === 'inProgress')
  const status = failed ? { icon: 'close', label: 'Some calls failed or were declined', className: 'failed' }
    : running ? { icon: 'progress', label: 'Running', className: 'inProgress' }
      : { icon: 'check', label: 'Completed', className: 'completed' }
  const runningTools = running ? items.filter(item => item.status === 'inProgress').map(activityTitle).join(' · ') : ''
  return (
    <details className="activity activity-group">
      <summary>
        <span className="activity-icon"><Icon name="terminal" className="size-3.5" /></span>
        <span className="activity-title">
          <span className="shrink-0">{items.length} tool calls</span>
          {runningTools && <span className="activity-purpose" title={runningTools}>{runningTools}</span>}
        </span>
        <span className={`activity-status ${status.className}`} role="img" aria-label={status.label} title={status.label}>
          <Icon name={status.icon} className="size-3.5" />
        </span>
      </summary>
      <div className="activity-group-list">
        {items.map(item => <Activity key={item.id} item={item} />)}
      </div>
    </details>
  )
}

function Conversation({ sessionId, snapshot, loading, onSuggestion, onEditImage }) {
  const [scrollingUp, setScrollingUp] = useState(false)
  const scroll = useRef(null)
  const follow = useRef(true)
  const older = useOlderPages(`/sessions/${sessionId}`, snapshot?.next, result => result.turns)
  const latest = snapshot?.turns || []
  const [retained, setRetained] = useState([])
  const previous = useRef([])
  const anchor = useRef(null)
  const turns = [...new Map([...older.items, ...retained, ...latest].map(turn => [turn.id, turn])).values()]
    .sort((first, second) => first.position - second.position)

  useEffect(() => {
    const first = latest[0]?.position
    if (first && (older.items.length || older.loading)) {
      const dropped = previous.current.filter(turn => turn.position < first)
      if (dropped.length) setRetained(items => [...items, ...dropped])
    }
    previous.current = latest
  }, [snapshot, older.items.length, older.loading])

  function loadOlder() {
    if (older.loading) return
    const element = scroll.current
    const visible = [...element.querySelectorAll('.exchange')]
      .find(article => article.getBoundingClientRect().bottom > element.getBoundingClientRect().top)
    anchor.current = visible && { element: visible, top: visible.getBoundingClientRect().top }
    follow.current = false
    void older.load()
  }

  function scrollToLatest() {
    if (follow.current && scroll.current) scroll.current.scrollTop = scroll.current.scrollHeight
  }
  useLayoutEffect(() => {
    if (anchor.current?.element.isConnected) {
      scroll.current.scrollTop += anchor.current.element.getBoundingClientRect().top - anchor.current.top
    }
    anchor.current = null
  }, [older.items.length])
  useEffect(scrollToLatest, [snapshot])
  return (
    <div className="conversation" ref={scroll} onScroll={event => {
      const element = event.currentTarget
      follow.current = element.scrollHeight - element.scrollTop - element.clientHeight < 80
      setScrollingUp(!follow.current)
    }}>
      {loading && <p className="conversation-loading muted" role="status">Đang tải phiên…</p>}
      {!loading && turns.length === 0 && (
        <div className="empty">
          <BrandMark className="welcome-mark" />
          <h1>Hôm nay bạn muốn làm gì?</h1>
          <p>Hỏi Codex về mã nguồn, tài liệu hoặc hình ảnh.</p>
          <div className="suggestions">
            {suggestions.map(({ icon, title, prompt }) => (
              <button key={title} type="button" className="suggestion" onClick={() => onSuggestion(prompt)}>
                <span className="suggestion-icon"><Icon name={icon} /></span>
                <span>{title}</span>
                <Icon name="arrow" className="suggestion-arrow size-4" />
              </button>
            ))}
          </div>
        </div>
      )}
      {older.next && <PageTrigger loading={older.loading} error={older.error} auto={scrollingUp}
        label="Tải tin nhắn cũ hơn" onLoad={loadOlder} />}
      {turns.map(turn => (
        <article key={turn.id} className="exchange">
          <div className="prompt">
            {turn.prompt && <div className="message-text">{turn.prompt}</div>}
            {(turn.images.length > 0 || turn.has_edit_preview) && <div className="image-grid">
              {turn.images.map(image => (
                <ChatFile key={image.id}
                  file={{ ...image, path: `input/${sessionId}/${image.id}` }}
                  onImageLoad={scrollToLatest} onEditImage={onEditImage} />
              ))}
              {turn.has_edit_preview && <figure className="chat-file chat-file-image">
                <ImagePreview src={apiUrl(`/sessions/${sessionId}/turns/${turn.id}/edit-preview`)}
                  alt={turn.image_edit?.type === 'expansion' ? 'Khung mở rộng đã gửi' : 'Vùng đã tô'}
                  onLoad={scrollToLatest} />
              </figure>}
            </div>}
          </div>
          <TurnReply turn={turn} sessionId={sessionId} onImageLoad={scrollToLatest} onEditImage={onEditImage} />
        </article>
      ))}
    </div>
  )
}

function App() {
  const [sessionPage, setSessionPage] = useState(null)
  const olderSessions = useOlderPages('/sessions', sessionPage?.next, result => result.items)
  const sessions = [...new Map([
    ...olderSessions.items, ...(sessionPage?.items || []),
  ].map(session => [session.id, session])).values()].sort((first, second) =>
    second.updated_at.localeCompare(first.updated_at) || second.id.localeCompare(first.id))
  const [selected, setSelected] = useState(() => {
    const params = new URLSearchParams(location.search)
    return params.has('session_id') ? params.get('session_id') : localStorage.getItem('chatbox-session')
  })
  const [snapshot, setSnapshot] = useState(null)
  const retryingEdit = useRef(false)
  const [retryPending, setRetryPending] = useState(false)
  const [status, setStatus] = useState({ codex: 'checking', active_session_id: null })
  const [error, setError] = useState('')
  const [menu, setMenu] = useState(false)
  const [preferredModel, setPreferredModel] = useState(() => localStorage.getItem('chatbox-model'))
  const [agent, setAgent] = useState(() => {
    const saved = localStorage.getItem('chatbox-agent')
    return agents.some(option => option.value === saved) ? saved : 'default'
  })
  const [deleting, setDeleting] = useState(null)
  const [confirmSession, setConfirmSession] = useState(null)
  const [browser, setBrowser] = useState({ can_link: false, linked: false })
  const [browserLink, setBrowserLink] = useState(null)
  const [linkAction, setLinkAction] = useState(false)
  const [redeeming, setRedeeming] = useState(() => new URLSearchParams(location.hash.slice(1)).has('link'))
  const [draft, setDraft] = useState('')
  const [reference, setReference] = useState(null)
  const drawer = useRef(null)
  const drawerToggle = useRef(null)
  const input = useRef(null)

  useEffect(() => {
    if (!menu) return
    const desktop = window.matchMedia('(min-width: 64rem)')
    if (desktop.matches) {
      setMenu(false)
      return
    }
    const close = () => setMenu(false)
    desktop.addEventListener('change', close)
    drawer.current.querySelector('.sidebar-close')?.focus()
    function keepFocus(event) {
      if (document.querySelector('.confirm-dialog[open]')) return
      if (event.key === 'Escape') {
        event.preventDefault()
        close()
      }
      if (event.key !== 'Tab') return
      const controls = [...drawer.current.querySelectorAll('button:not(:disabled), a[href]')]
      const first = controls[0]
      const last = controls.at(-1)
      if (event.shiftKey && document.activeElement === first) {
        event.preventDefault()
        last?.focus()
      } else if (!event.shiftKey && document.activeElement === last) {
        event.preventDefault()
        first?.focus()
      }
    }
    document.addEventListener('keydown', keepFocus)
    return () => {
      desktop.removeEventListener('change', close)
      document.removeEventListener('keydown', keepFocus)
      if (!desktop.matches) drawerToggle.current?.focus()
    }
  }, [menu])

  useEffect(() => {
    const viewport = window.visualViewport
    if (!viewport) return
    const root = document.documentElement
    let frame = 0
    let settleTimer = 0
    function syncViewport() {
      frame = 0
      if (viewport.scale !== 1 || viewport.height <= 0) return
      const height = Math.round(viewport.height)
      const hidden = Math.max(0, root.clientHeight - height)
      const top = Math.min(hidden, Math.max(0, Math.round(viewport.offsetTop)))
      root.style.setProperty('--chatbox-viewport', `${height}px`)
      root.style.setProperty('--chatbox-viewport-top', `${top}px`)
      root.style.setProperty('--chatbox-viewport-bottom', `${hidden - top}px`)
    }
    function scheduleViewport() {
      clearTimeout(settleTimer)
      cancelAnimationFrame(frame)
      // iOS reports intermediate sizes and offsets while the keyboard animates.
      // Apply the final pair together to avoid moving the composer twice.
      settleTimer = setTimeout(() => { frame = requestAnimationFrame(syncViewport) }, 120)
    }
    syncViewport()
    viewport.addEventListener('resize', scheduleViewport)
    viewport.addEventListener('scroll', scheduleViewport)
    return () => {
      viewport.removeEventListener('resize', scheduleViewport)
      viewport.removeEventListener('scroll', scheduleViewport)
      cancelAnimationFrame(frame)
      clearTimeout(settleTimer)
      root.style.removeProperty('--chatbox-viewport')
      root.style.removeProperty('--chatbox-viewport-top')
      root.style.removeProperty('--chatbox-viewport-bottom')
    }
  }, [])

  useEffect(() => {
    const code = new URLSearchParams(location.hash.slice(1)).get('link')
    if (code === null) return
    history.replaceState(null, '', `${location.pathname}${location.search}`)
    api('/browser-links/redeem', {
      method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ code }),
    }).then(() => location.reload()).catch(failure => {
      setError(failure.status === 422 ? 'Liên kết không hợp lệ.' : failure.message)
      setRedeeming(false)
    })
  }, [])

  useEffect(() => {
    if (redeeming) return
    const url = new URL(location.href)
    if (selected) url.searchParams.set('session_id', selected)
    else url.searchParams.delete('session_id')
    if (url.href !== location.href) history.replaceState(history.state, '', url)
    if (selected) localStorage.setItem('chatbox-session', selected)
    else localStorage.removeItem('chatbox-session')
    const query = selected ? `?${new URLSearchParams({ session_id: selected })}` : ''
    const stream = new EventSource(apiUrl(`/events${query}`))
    stream.onmessage = event => {
      const update = JSON.parse(event.data)
      setSessionPage(update.sessions)
      setStatus(update.status)
      setSnapshot(update.snapshot)
      setBrowser(update.browser)
      if (selected && !update.snapshot) setSelected(current => current === selected ? null : current)
    }
    stream.onerror = () => {
      setStatus(current => ({ ...current, codex: 'offline' }))
    }
    stream.addEventListener('scope-changed', () => {
      stream.close()
      location.reload()
    })
    return () => stream.close()
  }, [selected, redeeming])

  useEffect(() => {
    function syncSession() {
      setSelected(new URLSearchParams(location.search).get('session_id'))
      setReference(null)
    }
    window.addEventListener('popstate', syncSession)
    return () => window.removeEventListener('popstate', syncSession)
  }, [])

  function select(id) {
    if (id !== selected) setReference(null)
    setSelected(id)
    setMenu(false)
    setError('')
  }

  async function newSession() {
    try {
      const session = await api('/sessions', { method: 'POST' })
      select(session.id)
      return session
    } catch (failure) {
      setError(failure.message)
      return null
    }
  }

  async function removeSession(session) {
    if (deleting) return
    setConfirmSession(null)
    setDeleting(session.id)
    setError('')
    try {
      await api(`/sessions/${session.id}`, { method: 'DELETE' })
      setSessionPage(current => current && { ...current, items: current.items.filter(entry => entry.id !== session.id) })
      olderSessions.remove(session.id)
      setSelected(current => current === session.id ? null : current)
      setSnapshot(current => current?.session.id === session.id ? null : current)
    } catch (failure) {
      setError(failure.message)
    } finally {
      setDeleting(null)
    }
  }

  async function linkBrowser() {
    setError('')
    setLinkAction(true)
    try {
      const { url } = await api('/browser-links', { method: 'POST' })
      setBrowserLink(url)
    } catch (failure) {
      setError(failure.message)
    } finally {
      setLinkAction(false)
    }
  }

  async function unlinkBrowser() {
    setError('')
    setLinkAction(true)
    try {
      await api('/browser-links/current', { method: 'DELETE' })
      location.reload()
    } catch (failure) {
      setError(failure.message)
      setLinkAction(false)
    }
  }

  function changeModel(id) {
    setPreferredModel(id)
    localStorage.setItem('chatbox-model', id)
  }

  function changeAgent(value) {
    setAgent(value)
    localStorage.setItem('chatbox-agent', value)
  }

  const model = models.find(option => option.value === preferredModel) || models[0]

  async function submitTurn(path, body) {
    try {
      const accepted = await api(path, { method: 'POST', body })
      setSnapshot(current => {
        const turnId = accepted.turns.at(-1)?.id
        return current?.turns.some(turn => turn.id === turnId) ? current : accepted
      })
      return true
    } catch (failure) {
      setError(failure.message)
      return false
    }
  }

  async function retryEdit(turnId) {
    if (!selected || status.busy || retryingEdit.current) return false
    retryingEdit.current = true
    setRetryPending(true)
    setError('')
    try {
      return await submitTurn(`/sessions/${selected}/turns/${turnId}/retry-edit`)
    } finally {
      retryingEdit.current = false
      setRetryPending(false)
    }
  }

  async function send(text, files, agent, source, imageEdit, donorEdits) {
    setError('')
    const lastTurn = current?.turns.at(-1)
    const retryMessage = /^(?:hãy\s+)?(?:thử|làm)\s+lại(?:\s+(?:đi|nhé|nha|giúp tôi|giúp mình))*[.!?\s]*$/iu
    if (agent === 'editor' && !files.length && !source && lastTurn?.can_retry_edit && retryMessage.test(text.trim())) {
      return retryEdit(lastTurn.id)
    }
    const sessionId = selected || (await newSession())?.id
    if (!sessionId) return false
    const form = new FormData()
    form.append('text', text)
    form.append('agent', agent)
    if (source?.path) form.append('reference_path', source.path)
    else if (source) form.append('mask_attachment', String(files.indexOf(source)))
    if (imageEdit) {
      if (imageEdit.blob) form.append('editor_mask', imageEdit.blob, 'vung-chinh.png')
      if (imageEdit.layout) form.append('expand_canvas', JSON.stringify(imageEdit.layout.margins))
    }
    for (const edit of donorEdits) {
      form.append('donor_attachment', String(files.indexOf(edit.target)))
      form.append('donor_mask', edit.blob, 'vung-tham-chieu.png')
    }
    if (agent !== 'editor') form.append('model', model.value)
    files.forEach(file => form.append('files', file))
    return submitTurn(`/sessions/${sessionId}/turns`, form)
  }

  async function stop() {
    try {
      await api(`/sessions/${selected}/interrupt`, { method: 'POST' })
    } catch (failure) {
      setError(failure.message)
    }
  }

  const current = snapshot?.session.id === selected ? snapshot : null
  const title = current?.session.title || sessions.find(item => item.id === selected)?.title
  const running = current?.turns.at(-1)?.status === 'running'
  const busyElsewhere = !!status.busy && (!status.active_session_id || status.active_session_id !== selected)

  return (
    <div className="layout">
      {menu && <button type="button" className="sidebar-scrim" tabIndex={-1} aria-label="Đóng lịch sử" onClick={() => setMenu(false)} />}
      <aside id="history" ref={drawer} className={menu ? 'sidebar open' : 'sidebar'}
        role={menu ? 'dialog' : undefined} aria-modal={menu || undefined} aria-labelledby="history-title">
        <div className="brand">
          <BrandMark />
          <span>ChatBox</span>
          <IconButton icon="close" label="Đóng lịch sử" className="sidebar-close" onClick={() => setMenu(false)} />
        </div>
        <div className="sidebar-actions">
          <button type="button" className="new-session" onClick={newSession}><Icon name="plus" />Phiên mới</button>
          <a href="files" className="icon-button bordered sidebar-files" aria-label="Tệp" title="Tệp"><Icon name="folder" /></a>
        </div>
        {browser.can_link && <button type="button" className="quiet justify-start" disabled={linkAction} onClick={linkBrowser}>
          Dùng lịch sử trên web
        </button>}
        {browser.linked && <button type="button" className="quiet justify-start" disabled={linkAction} onClick={unlinkBrowser}>
          Ngắt liên kết local
        </button>}
        <h2 id="history-title">Lịch sử</h2>
        {menu && error && <p role="alert" className="inline-error sidebar-error">{error}</p>}
        <nav aria-label="Phiên đã lưu">
          {!sessions.length && <p className="history-empty">Chưa có phiên nào.</p>}
          {sessions.map(session => (
            <div key={session.id} className="session-row">
              <button type="button" className="session" disabled={session.deleting || deleting === session.id}
                aria-current={selected === session.id ? 'page' : undefined}
                title={session.title} onClick={() => select(session.id)}>
                <Icon name="chat" className="size-[1.1rem] shrink-0" />
                {session.active && <span className="dot" role="img" aria-label="Đang chạy" />}
                <span>{session.title}</span>
              </button>
              <IconButton icon="trash" className="delete-icon"
                label={`${session.deleting ? 'Xóa lại phiên' : 'Xóa phiên'} ${session.title}`}
                aria-busy={deleting === session.id}
                disabled={!!deleting || !!status.busy || session.active}
                onClick={() => setConfirmSession(session)} />
            </div>
          ))}
          {olderSessions.next && <PageTrigger loading={olderSessions.loading} error={olderSessions.error}
            onLoad={olderSessions.load} />}
        </nav>
      </aside>
      <main className="main" inert={menu || undefined}>
        <header className="chat-header">
          <IconButton icon="sidebar" label="Lịch sử" className="menu-button" ref={drawerToggle} aria-expanded={menu}
            aria-controls="history" onClick={() => setMenu(!menu)} />
          <div className="header-context">
            <strong title={title}>{title || 'Chat với Codex'}</strong>
            <span className={status.codex === 'ready' ? 'state ready' : 'state'} role="status">
              <span className="dot" /> {readiness[status.codex] || readiness.offline}
            </span>
          </div>
        </header>
        <Conversation key={selected} sessionId={selected} snapshot={current}
          loading={!!selected && !current && !error}
          onEditImage={file => {
            changeAgent('editor')
            setReference({ path: file.path, name: file.name, mime: file.mime })
            input.current?.focus({ preventScroll: true })
          }}
          onSuggestion={prompt => {
            setDraft(current => current ? `${current}\n${prompt}` : prompt)
            input.current?.focus({ preventScroll: true })
          }} />
        <section className="input-area" aria-label="Soạn tin nhắn">
          {!menu && error && <p role="alert" className="inline-error">{error}</p>}
          {busyElsewhere && <p className="muted">Codex đang xử lý một phiên khác.</p>}
          <Composer text={draft} setText={setDraft} inputRef={input}
            disabled={status.codex !== 'ready' || !!deleting || retryPending} busy={running || busyElsewhere}
            canStop={running} model={model.value} onModelChange={changeModel}
            agent={agent} onAgentChange={changeAgent}
            reference={reference?.path.split('/')[1] === selected ? reference : null}
            onClearReference={source => setReference(current => current === source ? null : current)}
            onSend={send} onStop={stop} />
          <p className="composer-hint">Enter để gửi <span aria-hidden="true">·</span> Shift + Enter để xuống dòng</p>
        </section>
      </main>
      {confirmSession && (
        <ConfirmDelete title="Xóa phiên" detail={`Phiên “${confirmSession.title}” và các tệp thuộc phiên sẽ bị xóa.`}
          onCancel={() => setConfirmSession(null)} onConfirm={() => void removeSession(confirmSession)} />
      )}
      {browserLink && <LinkBrowserDialog url={browserLink} onClose={() => setBrowserLink(null)} />}
    </div>
  )
}

const filesPage = window.location.pathname.endsWith('/files')
createRoot(document.getElementById('root')).render(filesPage ? <FilesPage /> : <App />)
