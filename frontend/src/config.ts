const STORAGE_KEY = 'pala_v2_api_base_url';
const ENV_DEFAULT = (import.meta.env.VITE_API_BASE_URL as string | undefined)?.trim() || 'http://127.0.0.1:8000';

export function getDefaultApiBaseUrl(): string {
  return ENV_DEFAULT.replace(/\/+$/, '');
}

export function getApiBaseUrl(): string {
  try {
    const saved = window.localStorage.getItem(STORAGE_KEY)?.trim();
    if (saved) {
      return saved.replace(/\/+$/, '');
    }
  } catch {
    // Ignore storage access errors and use configured default.
  }
  return getDefaultApiBaseUrl();
}

export function setApiBaseUrl(url: string): string {
  const normalized = url.trim().replace(/\/+$/, '');
  try {
    if (normalized) {
      window.localStorage.setItem(STORAGE_KEY, normalized);
    } else {
      window.localStorage.removeItem(STORAGE_KEY);
    }
  } catch {
    // Ignore storage access errors.
  }
  return normalized || getDefaultApiBaseUrl();
}
