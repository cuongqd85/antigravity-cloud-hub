const TOKEN_STORAGE_KEY = "boss_anti_hub_token";

export function getStoredToken(): string {
  try {
    return localStorage.getItem(TOKEN_STORAGE_KEY) || "";
  } catch {
    return "";
  }
}

export function setStoredToken(token: string): void {
  try {
    if (token) {
      localStorage.setItem(TOKEN_STORAGE_KEY, token);
    } else {
      localStorage.removeItem(TOKEN_STORAGE_KEY);
    }
  } catch {
    // Ignore storage quota errors
  }
}

export class ApiError extends Error {
  status: number;
  constructor(message: string, status: number) {
    super(message);
    this.status = status;
  }
}

export async function apiRequest<T>(
  path: string,
  options: RequestInit = {},
  onUnauthorized?: () => void
): Promise<T> {
  const token = getStoredToken();
  const headers = new Headers(options.headers || {});
  if (!headers.has("Content-Type") && options.body) {
    headers.set("Content-Type", "application/json");
  }
  if (token) {
    headers.set("X-Hub-Token", token);
  }

  const res = await fetch(path, {
    ...options,
    headers,
  });

  if (res.status === 401 && onUnauthorized) {
    setStoredToken("");
    onUnauthorized();
  }

  let data: unknown = null;
  const contentType = res.headers.get("content-type") || "";
  if (contentType.includes("application/json")) {
    data = await res.json();
  } else {
    const txt = await res.text();
    data = txt ? { detail: txt } : null;
  }

  if (!res.ok) {
    const errObj = data as { detail?: unknown } | null;
    const msg =
      typeof errObj?.detail === "string"
        ? errObj.detail
        : errObj?.detail
        ? JSON.stringify(errObj.detail)
        : `HTTP ${res.status}`;
    throw new ApiError(msg, res.status);
  }

  return data as T;
}

export function ensureHttpUrl(rawUrl?: string | null): string {
  const clean = (rawUrl || "").trim();
  if (!clean) return "";
  if (/^https?:\/\//i.test(clean)) return clean;
  return `https://${clean}`;
}

export function tokenPctOf(account: { token_used_pct?: number | null }): number {
  const val = Number(account.token_used_pct ?? 0);
  if (Number.isNaN(val)) return 0;
  return Math.max(0, Math.min(100, Math.round(val)));
}

export function tokenColorVar(pct: number): string {
  if (pct <= 60) return "var(--ready)";
  if (pct <= 85) return "var(--warn)";
  return "var(--cooldown)";
}
