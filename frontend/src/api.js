export function apiUrl(path) {
  return new URL(`api${path}`, document.baseURI).href
}

export async function api(path, options) {
  const response = await fetch(apiUrl(path), options)
  const data = await response.json()
  if (!response.ok) {
    const error = new Error(typeof data.detail === 'string' ? data.detail : 'Yêu cầu không hợp lệ.')
    error.status = response.status
    throw error
  }
  return data
}

export function fileUrl(path, download = false) {
  const query = new URLSearchParams({ path })
  if (download) query.set('download', 'true')
  return apiUrl(`/files/content?${query}`)
}

export function imageDetailContentUrl(path, download = false) {
  const query = new URLSearchParams({ path })
  if (download) query.set('download', 'true')
  return apiUrl(`/files/detail/content?${query}`)
}

export function filePreviewUrl(path) {
  const url = new URL('files', document.baseURI)
  url.searchParams.set('path', path)
  return url.href
}

export function fileRenderUrl(path) {
  return apiUrl(`/files/render?${new URLSearchParams({ path })}`)
}

export function fileCompactUrl(path) {
  return apiUrl(`/files/compact?${new URLSearchParams({ path })}`)
}
