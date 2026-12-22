/// <reference types="vite/client" />

export const API_BASE_URL = (
  import.meta.env.VITE_API_BASE_URL ??
  'https://b2b-company-search-api-6yjt44fdla-uc.a.run.app'
).replace(/\/+$/, '');

export function apiUrl(path: string): string {
  const normalized = path.startsWith('/') ? path : `/${path}`;
  return `${API_BASE_URL}${normalized}`;
}
