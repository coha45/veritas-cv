const API_ROOT = import.meta.env.VITE_API_ROOT || ''

export async function portalRequest(path, { token, ...options } = {}) {
  const response = await fetch(`${API_ROOT}/api/user-portal${path}`, {
    ...options,
    headers: {
      'Content-Type': 'application/json',
      ...(token ? { Authorization: `Bearer ${token}` } : {}),
      ...options.headers,
    },
  })

  const result = await response.json().catch(() => ({}))
  if (!response.ok) {
    throw new Error(result.detail || `Request failed (${response.status})`)
  }
  return result
}
