import type {
  AttemptRead,
  AuthRead,
  DashboardRead,
  HealthRead,
  ProblemRead,
  ReasoningPayload,
  ReasoningResponse,
  RegisterPayload,
  Subject,
} from "@/types/api";

const API_BASE_URL = (process.env.NEXT_PUBLIC_API_BASE_URL ?? "http://localhost:8001/api").replace(/\/+$/, "");

let accessToken: string | null = null;
let refreshInFlight: Promise<AuthRead> | null = null;
let onSessionExpired: (() => void) | null = null;

/** Raised for non-2xx responses; `status` lets callers tell 401/429/5xx apart. */
export class ApiError extends Error {
  constructor(
    message: string,
    readonly status: number,
  ) {
    super(message);
    this.name = "ApiError";
  }
}

export function setAccessToken(token: string | null) {
  accessToken = token;
}

/** Called once a protected request still gets 401 after trying to refresh the session. */
export function setSessionExpiredHandler(handler: (() => void) | null) {
  onSessionExpired = handler;
}

async function readError(response: Response): Promise<ApiError> {
  const fallback = `Lỗi ${response.status}`;
  let message = fallback;
  try {
    const body = (await response.json()) as { detail?: unknown };
    if (typeof body.detail === "string") {
      message = body.detail;
    } else if (Array.isArray(body.detail) && body.detail.length) {
      // FastAPI validation errors: [{ loc, msg, type }, ...]
      message = body.detail
        .map((item) => (item && typeof item === "object" && "msg" in item ? String(item.msg) : String(item)))
        .join("; ");
    }
  } catch {
    // Keep the HTTP status when the response is not JSON.
  }
  if (response.status >= 500 && message === fallback) {
    message = "Máy chủ đang gặp sự cố. Vui lòng thử lại sau.";
  }
  return new ApiError(message, response.status);
}

async function send(path: string, init: RequestInit | undefined, authenticated: boolean): Promise<Response> {
  const headers = new Headers(init?.headers);
  if (typeof init?.body === "string" && !headers.has("Content-Type")) {
    headers.set("Content-Type", "application/json");
  }
  if (authenticated && accessToken) {
    headers.set("Authorization", `Bearer ${accessToken}`);
  }
  try {
    return await fetch(`${API_BASE_URL}${path}`, { ...init, headers, credentials: "include" });
  } catch {
    throw new ApiError("Không kết nối được máy chủ. Hãy kiểm tra mạng hoặc thử lại sau.", 0);
  }
}

async function request<T>(path: string, init?: RequestInit, authenticated = false): Promise<T> {
  let response = await send(path, init, authenticated);

  // Access tokens are short-lived (ACCESS_TOKEN_MINUTES); renew once and retry.
  if (response.status === 401 && authenticated) {
    try {
      await refreshSession();
    } catch (exception) {
      // Only a rejected refresh ends the session; a network failure keeps the user signed in.
      if (exception instanceof ApiError && exception.status === 401) {
        setAccessToken(null);
        onSessionExpired?.();
        throw new ApiError("Phiên đăng nhập đã hết hạn. Vui lòng đăng nhập lại.", 401);
      }
      throw exception;
    }
    response = await send(path, init, authenticated);
  }

  if (!response.ok) {
    throw await readError(response);
  }
  return response.json() as Promise<T>;
}

export function getHealth(): Promise<HealthRead> {
  return request<HealthRead>("/health", { cache: "no-store" });
}

export function getProblems(subject?: Subject): Promise<ProblemRead[]> {
  const query = subject ? `?subject=${encodeURIComponent(subject)}` : "";
  return request<ProblemRead[]>(`/problems${query}`, { cache: "no-store" }, true);
}

export function reasonAboutProblem(payload: ReasoningPayload): Promise<ReasoningResponse> {
  return request<ReasoningResponse>("/reason", { method: "POST", body: JSON.stringify(payload) }, true);
}

export async function login(email: string, password: string): Promise<AuthRead> {
  const result = await request<AuthRead>("/auth/login", {
    method: "POST",
    body: JSON.stringify({ email, password }),
  });
  setAccessToken(result.access_token);
  return result;
}

export async function register(payload: RegisterPayload): Promise<AuthRead> {
  const result = await request<AuthRead>("/auth/register", {
    method: "POST",
    body: JSON.stringify(payload),
  });
  setAccessToken(result.access_token);
  return result;
}

/**
 * Rotate the refresh cookie and get a new access token. Concurrent callers share one
 * request: the server rotates the token, so a second parallel refresh would be rejected.
 */
export function refreshSession(): Promise<AuthRead> {
  if (!refreshInFlight) {
    refreshInFlight = request<AuthRead>("/auth/refresh", { method: "POST" })
      .catch(async (exception: unknown) => {
        // 409: another tab rotated the cookie a moment ago; the browser now holds the new one.
        if (exception instanceof ApiError && exception.status === 409) {
          await new Promise((resolve) => setTimeout(resolve, 300));
          return request<AuthRead>("/auth/refresh", { method: "POST" });
        }
        throw exception;
      })
      .then((result) => {
        setAccessToken(result.access_token);
        return result;
      })
      .finally(() => {
        refreshInFlight = null;
      });
  }
  return refreshInFlight;
}

export async function logout(): Promise<void> {
  try {
    await request<{ message: string }>("/auth/logout", { method: "POST" });
  } finally {
    setAccessToken(null);
  }
}

export function getDashboard(): Promise<DashboardRead> {
  return request<DashboardRead>("/me/dashboard", { cache: "no-store" }, true);
}

export function getAttempts(limit = 50): Promise<AttemptRead[]> {
  return request<AttemptRead[]>(`/me/attempts?limit=${limit}`, { cache: "no-store" }, true);
}
