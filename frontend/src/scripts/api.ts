export class ApiError extends Error {
  constructor(message: string, readonly status: number) {
    super(message);
  }
}

const TOKEN = "painel-token";
export const saveToken = (token: string) => localStorage.setItem(TOKEN, token);
export const clearToken = () => localStorage.removeItem(TOKEN);

export type Payment = "none" | "simulated" | "mercadopago";

export async function api<T = void>(path: string, method = "GET", body?: unknown): Promise<T> {
  const headers: Record<string, string> = {};
  // O login segue o padrão OAuth2 e vai como formulário. O resto vai em JSON.
  const isForm = body instanceof URLSearchParams;
  if (body && !isForm) headers["Content-Type"] = "application/json";
  const token = localStorage.getItem(TOKEN);
  if (token && (path.startsWith("/admin") || path === "/auth/me")) headers.Authorization = `Bearer ${token}`;

  let response: Response;
  try {
    response = await fetch(`/api${path}`, {
      method,
      headers,
      body: isForm ? body : body ? JSON.stringify(body) : undefined,
    });
  } catch {
    throw new ApiError("Sem conexão. Confira a internet e tente de novo.", 0);
  }
  if (response.status === 204) return undefined as T;
  const data = await response.json().catch(() => null);
  if (!response.ok) {
    // Erro de campo vem em lista. Só os escritos por nós ("Value error, ...") são para a pessoa ler.
    const own = Array.isArray(data?.detail) && data.detail.find((e: { type: string }) => e.type === "value_error");
    const detail =
      typeof data?.detail === "string" ? data.detail
      : own ? own.msg.replace("Value error, ", "")
      : "Algo deu errado. Tente de novo.";
    throw new ApiError(detail, response.status);
  }
  return data;
}

export interface Service {
  id: number;
  name: string;
  price_cents: number;
  slots: number;
  active: boolean;
}

export interface Reservation {
  code: string;
  status: "held" | "awaiting_pix" | "confirmed" | "expired" | "canceled" | "refund_pending" | "refunded";
  nickname: string | null;
  service_name: string;
  price_cents: number;
  start: string;
  end: string;
  seconds_left: number | null;
  pix_code: string | null;
  pix_qr: string | null;
  can_cancel: boolean;
}
