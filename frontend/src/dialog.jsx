import React, { useEffect, useId, useRef, useState } from 'react'
import { imageDetailContentUrl } from './api'
import { IconButton } from './ui'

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

function touchGeometry(points) {
  const [first, second] = points.values()
  return {
    x: (first.x + second.x) / 2, y: (first.y + second.y) / 2,
    distance: Math.max(1, Math.hypot(first.x - second.x, first.y - second.y)),
  }
}

function useEditorImage(target) {
  const [fileUrl, setFileUrl] = useState('')
  useEffect(() => {
    if (!(target instanceof File)) return
    const url = URL.createObjectURL(target)
    setFileUrl(url)
    return () => URL.revokeObjectURL(url)
  }, [target])
  return target instanceof File ? fileUrl : imageDetailContentUrl(target.path)
}

export function EditRegionDialog({ target, initialMask, onSave, onClose }) {
  const dialogRef = useModal()
  const titleId = useId()
  const canvasRef = useRef(null)
  const stageRef = useRef(null)
  const stroke = useRef(null)
  const touches = useRef(new Map())
  const pinch = useRef(null)
  const pendingTouch = useRef(null)
  const viewRef = useRef({ scale: 1, x: 0, y: 0 })
  const source = useEditorImage(target)
  const [size, setSize] = useState(null)
  const [pointer, setPointer] = useState(null)
  const [brush, setBrush] = useState(5)
  const [erase, setErase] = useState(false)
  const [error, setError] = useState('')
  const [saving, setSaving] = useState(false)
  const [view, setView] = useState(viewRef.current)

  const diameter = size ? Math.max(2, brush * Math.max(size.width, size.height) / 100) : 0
  const cursor = pointer && size && {
    left: `${pointer.x * 100}%`, top: `${pointer.y * 100}%`, width: `${diameter * 100 / size.width}%`,
  }

  async function prepare(image) {
    const canvas = canvasRef.current
    canvas.width = image.naturalWidth
    canvas.height = image.naturalHeight
    if (initialMask) {
      try {
        const bitmap = await createImageBitmap(initialMask)
        canvas.getContext('2d').drawImage(bitmap, 0, 0, canvas.width, canvas.height)
        bitmap.close()
      } catch {
        setError('Chưa mở được vùng đã tô. Bạn có thể tô lại.')
      }
    }
    setSize({ width: canvas.width, height: canvas.height })
  }

  function followPointer(event, paint = false) {
    const rect = event.currentTarget.getBoundingClientRect()
    const x = (event.clientX - rect.left) / rect.width
    const y = (event.clientY - rect.top) / rect.height
    setPointer({ x, y })
    if (paint) draw(x * size.width, y * size.height, event.pointerId)
  }

  function startPointer(event) {
    if (!size || event.button !== 0 || saving) return
    const canvas = event.currentTarget
    if (event.pointerType === 'touch') {
      if (touches.current.size >= 2) return
      touches.current.set(event.pointerId, { x: event.clientX, y: event.clientY })
      canvas.setPointerCapture(event.pointerId)
      if (touches.current.size === 2) {
        const rect = canvas.getBoundingClientRect()
        pinch.current = { ...touchGeometry(touches.current), view: viewRef.current,
          centerX: rect.left + rect.width / 2, centerY: rect.top + rect.height / 2 }
        pendingTouch.current = null
        stroke.current = null
        setPointer(null)
      } else if (touches.current.size === 1 && !pinch.current) {
        pendingTouch.current = touches.current.get(event.pointerId)
      }
    } else if (!stroke.current) {
      canvas.setPointerCapture(event.pointerId)
      followPointer(event, true)
    }
    setError('')
  }

  function movePointer(event) {
    if (!size || saving) return
    if (event.pointerType === 'touch' && touches.current.has(event.pointerId)) {
      touches.current.set(event.pointerId, { x: event.clientX, y: event.clientY })
      if (pinch.current) {
        if (touches.current.size < 2) return
        const start = pinch.current
        const current = touchGeometry(touches.current)
        const scale = clamp(start.view.scale * current.distance / start.distance, 1, 5)
        const factor = scale / start.view.scale
        const stage = stageRef.current
        const limitX = Math.max(0, (event.currentTarget.offsetWidth * scale - stage.clientWidth) / 2)
        const limitY = Math.max(0, (event.currentTarget.offsetHeight * scale - stage.clientHeight) / 2)
        const x = clamp(start.view.x + current.x - start.x + (start.x - start.centerX) * (1 - factor), -limitX, limitX)
        const y = clamp(start.view.y + current.y - start.y + (start.y - start.centerY) * (1 - factor), -limitY, limitY)
        viewRef.current = { scale, x, y }
        setView(viewRef.current)
        return
      }
      const start = pendingTouch.current
      if (start) {
        if (Math.hypot(event.clientX - start.x, event.clientY - start.y) < 4) return
        const rect = event.currentTarget.getBoundingClientRect()
        draw((start.x - rect.left) * size.width / rect.width,
          (start.y - rect.top) * size.height / rect.height, event.pointerId)
        pendingTouch.current = null
      }
    }
    followPointer(event, stroke.current?.pointerId === event.pointerId)
  }

  function finishPointer(event) {
    const wasTouch = touches.current.delete(event.pointerId)
    if (wasTouch && pendingTouch.current && event.type === 'pointerup') followPointer(event, true)
    if (wasTouch && !touches.current.size) {
      pendingTouch.current = null
      pinch.current = null
      setPointer(null)
    }
    if (stroke.current?.pointerId === event.pointerId) stroke.current = null
  }

  function draw(x, y, pointerId) {
    const start = stroke.current
    const context = canvasRef.current.getContext('2d')
    context.globalCompositeOperation = erase ? 'destination-out' : 'source-over'
    context.fillStyle = '#ff2876'
    context.strokeStyle = '#ff2876'
    context.lineWidth = diameter
    context.lineCap = 'round'
    context.beginPath()
    if (start) {
      context.moveTo(start.x, start.y)
      context.lineTo(x, y)
      context.stroke()
    } else {
      context.arc(x, y, diameter / 2, 0, 2 * Math.PI)
      context.fill()
    }
    stroke.current = { x, y, pointerId }
  }

  function save() {
    const canvas = canvasRef.current
    const { data } = canvas.getContext('2d').getImageData(0, 0, canvas.width, canvas.height)
    if (!data.some((value, index) => index % 4 === 3 && value >= 128)) {
      setError('Hãy tô vùng bạn muốn chỉnh.')
      return
    }
    setSaving(true)
    canvas.toBlob(blob => {
      if (blob) {
        onSave(blob)
      } else {
        setSaving(false)
        setError('Chưa lưu được vùng đã tô.')
      }
    }, 'image/png')
  }

  return (
    <dialog ref={dialogRef} className="confirm-dialog edit-region-dialog" aria-labelledby={titleId}
      onCancel={event => { event.preventDefault(); if (!saving) onClose() }}>
      <h2 id={titleId}>Chọn vùng sửa</h2>
      <p>Tô lên vùng được phép thay đổi. Dùng hai ngón tay để phóng to và di chuyển ảnh.</p>
      <div className="edit-region-tools">
        <IconButton icon="brush" label="Cọ tô" aria-pressed={!erase} disabled={saving}
          onClick={() => setErase(false)} />
        <IconButton icon="eraser" label="Tẩy" aria-pressed={erase} disabled={saving}
          onClick={() => setErase(true)} />
        <label>Cỡ cọ <input type="range" min="1" max="20" value={brush} disabled={saving}
          onChange={event => {
            setBrush(Number(event.target.value))
            setPointer({ x: .5, y: .5 })
          }} /><span aria-hidden="true">{brush}%</span></label>
      </div>
      <div className="edit-region-stage paint-stage" ref={stageRef}>
        <div className="edit-region-frame"
          style={{ transform: `translate(${view.x}px, ${view.y}px) scale(${view.scale})` }}>
          {source && <img src={source} alt={target.name} draggable="false"
            onLoad={event => void prepare(event.currentTarget)}
            onError={() => { setSize(null); setError('Trình duyệt chưa mở được ảnh nguồn.') }} />}
          <canvas ref={canvasRef} hidden={!size} aria-label="Vùng tô trên ảnh"
            onPointerDown={startPointer}
            onPointerEnter={event => { if (event.pointerType !== 'touch') followPointer(event) }}
            onPointerMove={movePointer}
            onPointerLeave={() => setPointer(null)}
            onPointerUp={finishPointer} onPointerCancel={finishPointer} onLostPointerCapture={finishPointer} />
          {cursor && <div className="edit-region-cursor-layer" aria-hidden="true">
            <span className={erase ? 'edit-region-cursor erase' : 'edit-region-cursor'} style={cursor} />
          </div>}
        </div>
      </div>
      {error && <p role="alert" className="inline-error">{error}</p>}
      <div className="dialog-actions">
        <button type="button" className="quiet" disabled={saving} onClick={onClose}>Hủy</button>
        <button type="button" className="primary" disabled={!size || saving} onClick={save}>Xác nhận</button>
      </div>
    </dialog>
  )
}

const expansionRatios = { '9:16': [9, 16], '1:1': [1, 1], '3:4': [3, 4] }
const centered = { x: .5, y: .5 }
const clamp = (value, min, max) => Math.min(max, Math.max(min, value))

export function ExpandImageDialog({ target, initialLayout, onSave, onClose }) {
  const dialogRef = useModal()
  const titleId = useId()
  const source = useEditorImage(target)
  const frame = useRef(null)
  const drag = useRef(null)
  const touches = useRef(new Map())
  const pinch = useRef(null)
  const [size, setSize] = useState(null)
  const [ratio, setRatio] = useState(initialLayout?.ratio || '9:16')
  const [scale, setScale] = useState(initialLayout?.scale ?? 80)
  const [position, setPosition] = useState(initialLayout?.position || centered)
  const [isDragging, setIsDragging] = useState(false)
  const [failed, setFailed] = useState(false)
  const [ratioWidth, ratioHeight] = expansionRatios[ratio]
  const minExtent = size ? Math.ceil(Math.max(size.width / ratioWidth, size.height / ratioHeight)) : 0
  const maxExtent = Math.floor(Math.sqrt(50_000_000 / (ratioWidth * ratioHeight)))
  const minScale = Math.max(35, Math.ceil(minExtent * 100 / maxExtent))
  const fits = minExtent <= maxExtent
  const effectiveScale = clamp(scale, minScale, 100)
  const extentAt = scale => Math.min(maxExtent, Math.ceil(minExtent * 100 / scale))
  const extent = extentAt(effectiveScale)
  const width = ratioWidth * extent
  const height = ratioHeight * extent
  const spaceX = size && fits ? width - size.width : 0
  const spaceY = size && fits ? height - size.height : 0
  const left = Math.round(spaceX * position.x)
  const top = Math.round(spaceY * position.y)
  const margins = [left, top, spaceX - left, spaceY - top]
  const shortest = size ? Math.min(size.width, size.height) : 0
  const band = Math.max(0, Math.min(96, Math.floor((shortest - 1) / 3),
    Math.max(2, Math.floor((shortest + 12) / 25))))
  const showBand = band > 0 && margins.some(Boolean)

  function moveImage(x, y) {
    setPosition(current => ({
      x: spaceX ? clamp(x / spaceX, 0, 1) : current.x,
      y: spaceY ? clamp(y / spaceY, 0, 1) : current.y,
    }))
  }

  function startDrag(event) {
    if (event.button !== 0 || !size || !fits) return
    const rect = frame.current.getBoundingClientRect()
    if (event.pointerType === 'touch') {
      if (touches.current.size >= 2) return
      touches.current.set(event.pointerId, { x: event.clientX, y: event.clientY })
      event.currentTarget.setPointerCapture(event.pointerId)
      if (touches.current.size === 2) {
        const start = touchGeometry(touches.current)
        pinch.current = { ...start, scale: effectiveScale,
          imageX: (start.x - rect.left) / rect.width * width - left,
          imageY: (start.y - rect.top) / rect.height * height - top }
        drag.current = null
        setIsDragging(false)
        return
      }
      if (pinch.current) return
    }
    if (drag.current || event.target.tagName !== 'IMG') return
    event.currentTarget.setPointerCapture(event.pointerId)
    drag.current = {
      id: event.pointerId, x: event.clientX, y: event.clientY, left, top,
      scaleX: width / rect.width, scaleY: height / rect.height,
    }
    setIsDragging(true)
  }

  function dragImage(event) {
    if (event.pointerType === 'touch') {
      if (!touches.current.has(event.pointerId)) return
      touches.current.set(event.pointerId, { x: event.clientX, y: event.clientY })
      if (pinch.current) {
        if (touches.current.size < 2) return
        const start = pinch.current
        const current = touchGeometry(touches.current)
        const nextScale = clamp(Math.round(start.scale * current.distance / start.distance), minScale, 100)
        const rect = frame.current.getBoundingClientRect()
        const nextExtent = extentAt(nextScale)
        const nextWidth = ratioWidth * nextExtent
        const nextHeight = ratioHeight * nextExtent
        const x = (current.x - rect.left) / rect.width * nextWidth - start.imageX
        const y = (current.y - rect.top) / rect.height * nextHeight - start.imageY
        setScale(nextScale)
        setPosition(previous => ({
          x: nextWidth > size.width ? clamp(x / (nextWidth - size.width), 0, 1) : previous.x,
          y: nextHeight > size.height ? clamp(y / (nextHeight - size.height), 0, 1) : previous.y,
        }))
        return
      }
    }
    const start = drag.current
    if (start?.id !== event.pointerId) return
    moveImage(start.left + (event.clientX - start.x) * start.scaleX,
      start.top + (event.clientY - start.y) * start.scaleY)
  }

  function finishDrag(event) {
    if (touches.current.delete(event.pointerId) && !touches.current.size) pinch.current = null
    if (drag.current?.id === event.pointerId) {
      drag.current = null
      setIsDragging(false)
    }
  }

  function moveWithKeyboard(event) {
    const direction = { ArrowLeft: [-1, 0], ArrowRight: [1, 0], ArrowUp: [0, -1], ArrowDown: [0, 1] }[event.key]
    if (!direction) return
    event.preventDefault()
    const step = event.shiftKey ? .1 : .02
    moveImage(left + direction[0] * Math.max(1, spaceX * step),
      top + direction[1] * Math.max(1, spaceY * step))
  }

  return (
    <dialog ref={dialogRef} className="confirm-dialog edit-region-dialog" aria-labelledby={titleId}
      onCancel={event => { event.preventDefault(); onClose() }}>
      <h2 id={titleId}>Mở rộng ảnh</h2>
      <p>Kéo ảnh để đặt vị trí. Chụm hoặc tách hai ngón để đổi cỡ ảnh trong khung.</p>
      <div className="expansion-controls">
        <div className="expansion-ratios" role="group" aria-label="Tỷ lệ khung">
          {Object.keys(expansionRatios).map(option => (
            <button key={option} type="button" className="quiet" aria-pressed={option === ratio}
              onClick={() => setRatio(option)}>{option}</button>
          ))}
        </div>
        <label>Cỡ ảnh <input type="range" min={Math.min(minScale, 100)} max="100" value={effectiveScale}
          disabled={!size || !fits} onChange={event => setScale(Number(event.target.value))} /></label>
      </div>
      <div className="edit-region-stage expansion-stage">
        <div ref={frame} className="expansion-preview" hidden={!size || !fits}
          onPointerDown={startDrag} onPointerMove={dragImage}
          onPointerUp={finishDrag} onPointerCancel={finishDrag} onLostPointerCapture={finishDrag} style={size && fits ? {
          '--canvas-ratio': width / height,
          '--photo-left': `${left * 100 / width}%`, '--photo-top': `${top * 100 / height}%`,
          '--photo-width': `${size.width * 100 / width}%`, '--photo-height': `${size.height * 100 / height}%`,
          '--edge-x': `${band * 100 / size.width}%`, '--edge-y': `${band * 100 / size.height}%`,
        } : undefined}>
          {source && <img className={isDragging ? 'dragging' : undefined} src={source} alt={target.name}
            tabIndex={0} aria-label="Ảnh trong khung, dùng phím mũi tên để di chuyển" draggable="false"
            onKeyDown={moveWithKeyboard} onLoad={event => {
            setSize({ width: event.currentTarget.naturalWidth, height: event.currentTarget.naturalHeight })
          }} onError={() => setFailed(true)} />}
          {showBand && <div className="expansion-edge-overlay" aria-hidden="true">
            {['left', 'top', 'right', 'bottom'].map((side, index) => margins[index] > 0 &&
              <span key={side} className={side} />)}
          </div>}
          <div className="expansion-grid" aria-hidden="true" />
        </div>
      </div>
      {failed && <p role="alert" className="inline-error">Trình duyệt chưa mở được ảnh nguồn.</p>}
      {!fits && <p role="alert" className="inline-error">Ảnh quá lớn cho tỷ lệ này. Hãy thử tỷ lệ khác.</p>}
      <div className="dialog-actions">
        {size && fits && <p className="expansion-size" role="status">{width} × {height} px</p>}
        <button type="button" className="quiet" onClick={onClose}>Hủy</button>
        <button type="button" className="primary"
          disabled={!size || failed || !fits || (!spaceX && !spaceY)} onClick={() => onSave({
            ratio, scale: effectiveScale, position, margins,
          })}>Xác nhận</button>
      </div>
    </dialog>
  )
}
