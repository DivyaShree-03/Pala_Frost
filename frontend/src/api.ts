export class RequestTimeoutError extends Error {
  constructor() {
    super('REQUEST_TIMEOUT');
  }
}

export class HttpStatusError extends Error {
  status: number;
  constructor(status: number) {
    super(`HTTP ${status}`);
    this.status = status;
  }
}

export interface FetchRetryOptions extends RequestInit {
  timeoutMs?: number;
  retries?: number;
  retryDelayMs?: number;
  externalSignal?: AbortSignal;
}

/**
 * Fetch JSON with per-attempt timeout and bounded retries on transient network,
 * timeout, or 5xx responses (never retrying 4xx or explicit caller aborts).
 */
export async function fetchJsonWithTimeout<T>(
  url: string,
  opts: FetchRetryOptions = {}
): Promise<T> {
  const {
    timeoutMs = 15000,
    retries = 1,
    retryDelayMs = 450,
    externalSignal,
    ...init
  } = opts;

  let lastErr: unknown;
  const maxAttempts = Math.max(1, 1 + retries);

  for (let attempt = 0; attempt < maxAttempts; attempt++) {
    if (externalSignal?.aborted) {
      throw new DOMException('Aborted', 'AbortError');
    }

    const controller = new AbortController();
    let timedOut = false;
    const timer = globalThis.setTimeout(() => {
      timedOut = true;
      controller.abort();
    }, timeoutMs);
    const onAbort = () => controller.abort();
    externalSignal?.addEventListener('abort', onAbort);

    try {
      const res = await fetch(url, { ...init, signal: controller.signal });
      if (!res.ok) {
        throw new HttpStatusError(res.status);
      }
      return (await res.json()) as T;
    } catch (err) {
      if (externalSignal?.aborted) {
        throw err;
      }
      lastErr = timedOut ? new RequestTimeoutError() : err;
      const isClientError = err instanceof HttpStatusError && err.status >= 400 && err.status < 500;
      if (isClientError || attempt >= maxAttempts - 1) {
        throw lastErr;
      }
      await new Promise((resolve) => globalThis.setTimeout(resolve, retryDelayMs));
    } finally {
      globalThis.clearTimeout(timer);
      externalSignal?.removeEventListener('abort', onAbort);
    }
  }

  throw lastErr;
}
