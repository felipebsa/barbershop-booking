export class ApiError extends Error {
  constructor(message: string, readonly status: number) {
    super(message);
  }
}

export async function api<T = void>(path: string, method = "GET", body?: unknown): Promise<T> {
  let response: Response;
  try {
    response = await fetch(`/api${path}`, {
      method,
      headers: body ? { "Content-Type": "application/json" } : {},
      body: body ? JSON.stringify(body) : undefined,
    });
  } catch {
    throw new ApiError("Sem conexão. Confira a internet e tente de novo.", 0);
  }
  if (response.status === 204) return undefined as T;
  const data = await response.json().catch(() => null);
  if (!response.ok) {
    const detail = typeof data?.detail === "string" ? data.detail : "Algo deu errado. Tente de novo.";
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
}
