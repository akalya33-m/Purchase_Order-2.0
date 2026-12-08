// Vite injects this origin at build time; an empty value keeps local requests
// relative so the development server can forward them through its /api proxy.
const configuredApiBaseUrl = import.meta.env.VITE_API_BASE_URL || ''
const apiBaseUrl = configuredApiBaseUrl.replace(/\/+$/, '')

export function apiUrl(path) {
  const route = path.startsWith('/') ? path : `/${path}`
  if (!apiBaseUrl) return route

  // Only production needs the API prefix removed because it calls the backend
  // origin directly instead of going through the Vite development proxy.
  const backendRoute = route.replace(/^\/api(?=\/|$)/, '')
  return `${apiBaseUrl}${backendRoute}`
}

export function apiFetch(path, options) {
  return fetch(apiUrl(path), options)
}
