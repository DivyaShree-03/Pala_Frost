const ENV_API_BASE_URL =
  (import.meta.env.VITE_API_BASE_URL as string | undefined)?.trim() || 'http://127.0.0.1:8000';

export function getApiBaseUrl(): string {
  return ENV_API_BASE_URL.replace(/\/+$/, '');
}
