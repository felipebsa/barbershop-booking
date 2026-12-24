import { api, ApiError, type Payment, type Reservation } from "./api";
import { icon, setLabel } from "./icons";
import { clock, dayOf, longDay, money, tidyPhone, timeOf } from "./format";

interface Options {
  hold_minutes: number;
  pix_minutes: number;
  payment: Payment;
}

// Os códigos das reservas deste aparelho. Quem marca para si e para o filho tem duas.
const STORAGE = "reservas";
const $ = <T extends HTMLElement>(id: string) => document.getElementById(id) as T;
const sheet = $<HTMLDialogElement>("checkout");
const form = $<HTMLFormElement>("checkout-form");
const error = $("checkout-error");

let reservation: Reservation;
let booked: Reservation[] = [];
let options: Options;
let onChange = () => {};
let deadline = 0;
let ticking = 0;
let polling = 0;

function savedCodes(): string[] {
  const old = localStorage.getItem("reserva"); // antes só a última era lembrada
  if (old) {
    localStorage.removeItem("reserva");
    keepCodes([old]);
  }
  try {
    const codes = JSON.parse(localStorage.getItem(STORAGE) ?? "[]");
    return Array.isArray(codes) ? codes : [];
  } catch {
    return [];
  }
}
function keepCodes(codes: string[]) {
  localStorage.setItem(STORAGE, JSON.stringify(codes));
}
const remember = (code: string) => keepCodes([...new Set([...savedCodes(), code])]);
const forget = (code: string) => keepCodes(savedCodes().filter((saved) => saved !== code));

const MESSAGES: Partial<Record<Reservation["status"], [string, string]>> = {
  expired: ["O tempo acabou", "O horário voltou para a agenda e nada foi cobrado. Se você já pagou, espere um instante: o Pix é conferido e devolvido se o horário tiver sido ocupado."],
  canceled: ["Reserva cancelada", "A barbearia cancelou este horário."],
  refunded: ["Pix devolvido", "Este horário não está mais reservado e o valor voltou para a sua conta."],
  refund_pending: ["Pix em devolução", "Este horário não está mais reservado. O valor está voltando para a sua conta."],
};

function render() {
  const { status } = reservation;
  const waiting = status === "held" || status === "awaiting_pix";
  for (const step of sheet.querySelectorAll<HTMLElement>("[data-step]")) {
    step.hidden = !step.dataset.step!.split(" ").includes(status);
  }
  const title =
    status === "held" ? "Este horário é seu por enquanto"
    : status === "awaiting_pix" ? "Pague para confirmar"
    : status === "confirmed" ? `Marcado, ${reservation.nickname}!`
    : MESSAGES[status]![0];
  const symbol = { awaiting_pix: "pix", confirmed: "circle-check" }[status as string];
  $("checkout-title").replaceChildren(...(symbol ? [icon(symbol)] : []), title);
  $("checkout-title").firstElementChild?.classList.add("text-good", "pop");
  $("checkout-service").textContent = reservation.service_name;
  $("checkout-price").textContent = money(reservation.price_cents);
  $("checkout-day").textContent = longDay(dayOf(reservation.start));
  $("checkout-time").textContent = `${timeOf(reservation.start)} às ${timeOf(reservation.end)}`;
  $("checkout-message").textContent =
    status === "expired" && options.payment === "none"
      ? "O horário voltou para a agenda. Escolha de novo para marcar."
      : (MESSAGES[status]?.[1] ?? "");
  setLabel($("checkout-close"), "x", waiting ? "Desistir do horário" : "Fechar");
  $("checkout-timer").hidden = !waiting;
  if (options.payment !== "simulated") $("checkout-demo").hidden = true;
  $("checkout-test").hidden = options.payment !== "simulated";
  setLabel($("pix-copy"), "copy", "Copiar código Pix");
  if (reservation.pix_qr) {
    $<HTMLImageElement>("pix-qr").src = reservation.pix_qr;
    $<HTMLInputElement>("pix-code").value = reservation.pix_code!;
  }

  clearInterval(ticking);
  clearTimeout(polling);
  if (waiting) {
    deadline = Date.now() + reservation.seconds_left! * 1000;
    tick();
    ticking = window.setInterval(tick, 250);
    if (status === "awaiting_pix") polling = window.setTimeout(poll, 2500);
  } else if (status === "confirmed") {
    showBooked([...booked.filter((r) => r.code !== reservation.code), reservation]);
  } else {
    forget(reservation.code);
  }
}

function tick() {
  const total = (reservation.status === "held" ? options.hold_minutes : options.pix_minutes) * 60;
  const left = Math.max(0, Math.ceil((deadline - Date.now()) / 1000));
  $("checkout-clock").textContent = clock(left);
  $("checkout-bar").style.width = `${Math.min(100, (left / total) * 100)}%`;
  if (left === 0 && reservation.status === "held") {
    reservation.status = "expired";
    render();
    onChange();
  }
}

function update(fresh: Reservation) {
  const changed = fresh.status !== reservation.status;
  reservation = fresh;
  if (changed) {
    render();
    onChange();
  } else {
    polling = window.setTimeout(poll, 2500);
  }
}

async function poll() {
  clearTimeout(polling);
  try {
    update(await api<Reservation>(`/reservations/${reservation.code}`));
  } catch {
    polling = window.setTimeout(poll, 4000); // sem sinal: continua tentando
  }
}

export function openReservation(fresh: Reservation, settings: Options, changed: () => void) {
  reservation = fresh;
  options = settings;
  onChange = changed;
  remember(fresh.code);
  error.hidden = true;
  render();
  sheet.showModal();
}

/** Quem vai ao aplicativo do banco e volta pode encontrar a página recarregada. */
export async function resumeReservation(settings: Options, changed: () => void) {
  options = settings;
  onChange = changed;
  const found = await Promise.all(
    savedCodes().map((code) =>
      api<Reservation>(`/reservations/${code}`).catch((problem: ApiError) => {
        if (problem.status === 404) forget(code);
      }),
    ),
  );
  const saved = found.filter((r) => !!r);
  const over = saved.filter((r) => r.status === "confirmed" && Date.parse(r.end) < Date.now());
  over.forEach((r) => forget(r.code));
  showBooked(saved.filter((r) => r.status === "confirmed" && !over.includes(r)));
  const unfinished = saved.find((r) => r.status !== "confirmed");
  if (unfinished) openReservation(unfinished, settings, changed);
}

function showBooked(list: Reservation[]) {
  booked = list.sort((a, b) => a.start.localeCompare(b.start));
  $("booked").hidden = !booked.length;
  $("booked").replaceChildren(...booked.map(bookedRow));
}

function bookedRow(item: Reservation) {
  const row = document.createElement("li");
  row.className = "appear grid justify-items-start gap-4 bg-navy px-5 py-5";
  const text = document.createElement("p");
  text.textContent = `${item.nickname}, seu horário é ${longDay(dayOf(item.start))}, às ${timeOf(item.start)}.`;
  row.append(text);
  if (!item.can_cancel) return row;

  const button = document.createElement("button");
  button.type = "button";
  button.className = "btn min-h-12 bg-white text-night";
  setLabel(button, "calendar-x", "Desmarcar");
  button.addEventListener("click", async () => {
    if (!button.dataset.sure) {
      button.dataset.sure = "1";
      setLabel(button, "calendar-x", "Toque de novo para desmarcar");
      return;
    }
    button.disabled = true;
    try {
      const { status } = await api<Reservation>(`/reservations/${item.code}/cancel`, "POST");
      forget(item.code);
      booked = booked.filter((r) => r !== item);
      button.remove();
      text.textContent =
        status === "canceled" ? "Horário desmarcado. Se quiser, escolha outro abaixo." : "Horário desmarcado. O Pix está voltando para a sua conta.";
      onChange();
    } catch (problem) {
      const { message, status } = problem as ApiError;
      text.textContent = message;
      button.hidden = status !== 0; // sem internet, dá para tentar de novo
    }
    button.disabled = false;
  });
  row.append(button);
  return row;
}

async function submit(button: HTMLButtonElement, action: () => Promise<Reservation>) {
  error.hidden = true;
  button.disabled = true;
  try {
    reservation = await action();
    render();
    onChange();
  } catch (problem) {
    const { message, status } = problem as ApiError;
    if (status === 404 || status === 410) {
      reservation.status = "expired";
      render();
      onChange();
    } else {
      error.textContent = message;
      error.hidden = false;
    }
  }
  button.disabled = false;
}

$("phone").addEventListener("change", (event) => {
  const input = event.currentTarget as HTMLInputElement;
  input.value = tidyPhone(input.value);
});
form.addEventListener("submit", (event) => {
  event.preventDefault();
  const nickname = $<HTMLInputElement>("nickname").value;
  const phone = $<HTMLInputElement>("phone").value;
  const step = options.payment === "none" ? "confirm" : "pix";
  submit($("checkout-submit") as HTMLButtonElement, () =>
    api(`/reservations/${reservation.code}/${step}`, "POST", { nickname, phone }),
  );
});

$("checkout-test").addEventListener("click", (event) =>
  submit(event.currentTarget as HTMLButtonElement, () => api(`/simulator/${reservation.code}/pay`, "POST")),
);

$("pix-copy").addEventListener("click", async () => {
  const input = $<HTMLInputElement>("pix-code");
  const button = $("pix-copy");
  try {
    await navigator.clipboard.writeText(input.value);
    setLabel(button, "check", "Copiado! Agora abra o banco");
  } catch {
    input.select();
    setLabel(button, "copy", "Selecionado, agora copie");
  }
  setTimeout(() => setLabel(button, "copy", "Copiar código Pix"), 4000);
});

async function close() {
  clearInterval(ticking);
  clearTimeout(polling);
  sheet.close();
  if (reservation.status === "held" || reservation.status === "awaiting_pix") {
    forget(reservation.code);
    await api(`/reservations/${reservation.code}`, "DELETE").catch(() => {});
    onChange();
  }
}
$("checkout-close").addEventListener("click", close);
sheet.addEventListener("cancel", (event) => {
  event.preventDefault();
  // Com o Pix na tela, só o botão "Desistir" cancela: Esc sem querer perderia o pagamento.
  if (reservation.status !== "awaiting_pix") close();
});
document.addEventListener("visibilitychange", () => {
  if (!document.hidden && sheet.open && reservation.status === "awaiting_pix") poll();
});
