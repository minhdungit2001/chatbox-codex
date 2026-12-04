import React, { useEffect, useRef, useState } from 'react'
import { api } from './api'

export function useOlderPages(path, firstCursor, getItems) {
  const [page, setPage] = useState(null)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState('')
  const request = useRef(null)
  const next = page ? page.next : firstCursor

  useEffect(() => () => request.current?.abort(), [])

  async function load() {
    if (!next || request.current) return
    const controller = new AbortController()
    request.current = controller
    setLoading(true)
    setError('')
    try {
      const response = await api(`${path}?${new URLSearchParams(next)}`, { signal: controller.signal })
      if (!controller.signal.aborted) {
        setPage({ items: [...(page?.items || []), ...getItems(response)], next: response.next })
      }
    } catch (failure) {
      if (!controller.signal.aborted) setError(failure.message)
    } finally {
      request.current = null
      if (!controller.signal.aborted) setLoading(false)
    }
  }

  function remove(id) {
    setPage(current => current && { ...current, items: current.items.filter(item => item.id !== id) })
  }

  return { items: page?.items || [], next, loading, error, load, remove }
}

export function PageTrigger({ loading, error, onLoad, auto = true, label = 'Tải thêm' }) {
  const button = useRef(null)
  const load = useRef(onLoad)
  useEffect(() => { load.current = onLoad }, [onLoad])

  useEffect(() => {
    if (!auto || loading || error) return
    const observer = new IntersectionObserver(([entry]) => {
      if (entry.isIntersecting) load.current()
    })
    observer.observe(button.current)
    return () => observer.disconnect()
  }, [auto, loading, error])

  return (
    <div className="p-2 text-center">
      {error && <p role="alert" className="inline-error">{error}</p>}
      <button ref={button} type="button" className="quiet" disabled={loading} onClick={onLoad}>
        {loading ? 'Đang tải…' : error ? 'Thử lại' : label}
      </button>
    </div>
  )
}
