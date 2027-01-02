import { t } from "./i18n";

export class ApiError extends Error {
  constructor(
    message: string,
    readonly status: number,
  ) {
    super(message);
  }
}

async function request<T>(method: string, path: string, body?: unknown): Promise<T> {
  const form = body instanceof FormData; // the browser writes its own heading for it
  const raw = body instanceof Blob || form;
  let response: Response;
  try {
    response = await fetch(`/api${path}`, {
      method,
      credentials: "same-origin",
      headers: body === undefined || form ? undefined : { "Content-Type": raw ? "application/octet-stream" : "application/json" },
      body: body === undefined ? undefined : raw ? body : JSON.stringify(body),
    });
  } catch {
    throw new ApiError(t("errors.unreachable"), 0);
  }
  if (response.status === 204) return undefined as T;
  const data: unknown = await response.json().catch(() => null);
  if (!response.ok) {
    const detail = (data as { detail?: unknown } | null)?.detail;
    throw new ApiError(typeof detail === "string" ? detail : t("errors.failed", { status: response.status }), response.status);
  }
  return data as T;
}

/** Whether ScoutOS itself answers. The browser only knows about the internet, which a server at home does not need. */
export const reachable = (): Promise<boolean> => fetch("/api/health", { cache: "no-store" }).then((answer) => answer.status < 502, () => false);

export const api = {
  get: <T>(path: string) => request<T>("GET", path),
  post: <T>(path: string, body?: unknown) => request<T>("POST", path, body),
  put: <T>(path: string, body?: unknown) => request<T>("PUT", path, body),
  patch: <T>(path: string, body?: unknown) => request<T>("PATCH", path, body),
  upload: <T>(path: string, file: Blob) => request<T>("POST", path, file),
  /** As a form, the way a file input would send it. */
  form: <T>(path: string, file: File) => {
    const form = new FormData();
    form.append("file", file);
    return request<T>("POST", path, form);
  },
  delete: <T = void>(path: string) => request<T>("DELETE", path),
};
