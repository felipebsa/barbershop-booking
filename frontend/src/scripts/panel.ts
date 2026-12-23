import { loadAlerts, turnOff } from "./alerts";
import { loadHours, reloadDaysOff } from "./hours";
import { api, ApiError, clearToken, saveToken, type Service } from "./api";
import { icon, setLabel } from "./icons";
import { addDays, dayNumber, dayOf, longDay, money, phoneLabel, tidyPhone, timeOf, weekdayShort, weekDays, weekLabel } from "./format";

interface Booking {
  code: string;
  status: string;
  nickname: string | null;
  phone: string | null;
  service_name: string;
  price_cents: number;
  start: string;
  end: string;
  paid: boolean;
}
interface Slot {
  start: string;
  end: string;
  closed: boolean;
  reservation: Booking | null;
}
interface Week {
  week: string;
  now: string;
  slot_minutes: number;
  slots: Slot[];
  days_off: DayOff[];
  refunds_pending: { nickname: string; price_cents: number; start: string }[];
}

interface DayOff {
  id: number;
  start_date: string;
  end_date: string;
}
export interface Outside {
  nickname: string;
  phone: string | null;
  start: string;
}

const $ = <T extends HTMLElement>(id: string) => document.getElementById(id) as T;
const slotSheet = $<HTMLDialogElement>("slot-sheet");
const bookForm = $<HTMLFormElement>("book-form");
const edit = $<HTMLButtonElement>("edit");

let week: Week;
let services: Service[] = [];
let activeDay = "";
let selected: Slot;
let editing = false;
let moving: Booking | null = null;
let request = 0;
let noticeTimer = 0;

export function say(message: string, failed = false) {
  const notice = $("notice");
  notice.textContent = message;
  notice.hidden = false;
  notice.style.background = failed ? "var(--color-red)" : "var(--color-navy)";
  clearTimeout(noticeTimer);
  noticeTimer = window.setTimeout(() => (notice.hidden = true), 6000);
}

const whatsappTo = (phone: string, nickname: string, start: string) =>
  `https://wa.me/${phone}?text=${encodeURIComponent(`Oi, ${nickname}! É sobre o seu horário de ${longDay(dayOf(start))}, às ${timeOf(start)}.`)}`;

/** Reservas que ficaram fora dos horários novos. Fica na tela até o dono dizer que avisou. */
export function warnOutside(outside: Outside[]) {
  if (!outside.length) return;
  $("warn-text").textContent =
    `${outside.length === 1 ? "Uma reserva continua marcada" : `${outside.length} reservas continuam marcadas`} fora dos novos horários. ` +
    "Combine com o cliente e, na Agenda, mude ou cancele.";
  $("warn-list").replaceChildren(
    ...outside.map((o) => {
      const item = document.createElement("li");
      item.className = "flex flex-wrap items-center gap-x-4";
      const name = document.createElement("strong");
      name.textContent = `${o.nickname}, ${longDay(dayOf(o.start))} às ${timeOf(o.start)}`;
      item.append(name);
      if (o.phone) {
        const link = document.createElement("a");
        link.className = "link with-icon py-2";
        link.target = "_blank";
        link.rel = "noopener";
        link.href = whatsappTo(o.phone, o.nickname, o.start);
        setLabel(link, "whatsapp", "Chamar");
        item.append(link);
      }
      return item;
    }),
  );
  $("warn").hidden = false;
}
$("warn-close").addEventListener("click", () => ($("warn").hidden = true));

export const reloadWeek = () => load(week.week).catch(fail);

function show(logged: boolean) {
  $("login").hidden = logged;
  $("panel").hidden = !logged;
}

/** Roda uma ação do painel, avisa o resultado e atualiza a agenda. */
async function run(action: () => Promise<unknown>, done?: string) {
  try {
    await action();
    if (done) say(done);
  } catch (error) {
    fail(error);
  }
  await load(week?.week).catch(fail);
}

export function fail(error: unknown) {
  if (error instanceof ApiError && error.status === 401) {
    clearToken();
    show(false);
  } else say((error as Error).message, true);
}

async function load(start?: string) {
  const current = ++request;
  const data = await api<Week>(`/admin/week${start ? `?start=${start}` : ""}`);
  if (current !== request) return;
  week = data;
  render();
}

const toMinutes = (time: string) => Number(time.slice(0, 2)) * 60 + Number(time.slice(3));
const toTime = (total: number) =>
  `${String(Math.floor(total / 60)).padStart(2, "0")}:${String(total % 60).padStart(2, "0")}`;

/** No modo de edição, os vãos do dia aparecem como horários fechados que dá para abrir. */
function closedTimes(slots: Slot[]) {
  const step = week.slot_minutes;
  const busy = slots.map((slot) => [toMinutes(timeOf(slot.start)), toMinutes(timeOf(slot.end)) || 1440]);
  const result: string[] = [];
  let cursor = Math.min(8 * 60, ...busy.map(([from]) => from));
  const end = Math.max(20 * 60, ...busy.map(([, to]) => to));
  while (cursor + step <= end) {
    const clash = busy.find(([from, to]) => cursor < to && cursor + step > from);
    if (clash) {
      cursor = clash[1];
    } else {
      result.push(toTime(cursor));
      cursor += step;
    }
  }
  return result;
}

function cell(time: string, text: string, kind: string, action?: () => void, symbol?: string) {
  const button = document.createElement("button");
  button.type = "button";
  button.className = `cell ${kind}`;
  button.disabled = !action;
  const label = document.createElement("span");
  label.textContent = text;
  button.append(time, label);
  if (symbol) button.append(icon(symbol));
  button.title = text;
  if (action) button.addEventListener("click", action);
  return button;
}

function slotCell(slot: Slot) {
  const time = timeOf(slot.start);
  const booking = slot.reservation;
  const past = slot.start < week.now ? " past" : "";
  if (!booking) {
    if (past) return cell(time, "", `free${past}`, editing || moving ? undefined : () => openSlot(slot));
    if (moving) {
      const { code } = moving;
      return cell(time, "mudar para cá", "free", () => {
        setMoving(null);
        run(() => api(`/admin/reservations/${code}/move`, "POST", { start: slot.start }), "Horário mudado.");
      });
    }
    if (editing) return cell(time, "aberto", "free", () => toggle(slot.start, false), "lock-open");
    return cell(time, "livre", "free", () => openSlot(slot));
  }
  if (booking.status === "no_show") {
    return cell(time, `${booking.nickname}, não veio`, "free past", editing || moving ? undefined : () => openSlot(slot), "user-round-x");
  }
  if (booking.status !== "confirmed") return cell(time, "pagando agora", "held", undefined, "hourglass");
  const kind = `booked${booking.paid ? "" : " unpaid"}${past}`;
  return cell(time, booking.nickname!, kind, editing || moving ? undefined : () => openSlot(slot), booking.paid ? "pix" : "banknote");
}

const toggle = (start: string, open: boolean) =>
  run(() => api("/admin/slots", "PUT", { start, open }));

function render() {
  const today = dayOf(week.now);
  const days = weekDays(week.week);
  if (!days.includes(activeDay)) activeDay = days.includes(today) ? today : days[0];
  $("week-label").textContent = weekLabel(week.week);

  const booked = new Map(
    week.slots.filter((s) => s.reservation?.status === "confirmed").map((s) => [s.reservation!.code, s.reservation!]),
  );
  const paid = [...booked.values()].filter((b) => b.paid).reduce((sum, b) => sum + b.price_cents, 0);
  const free = week.slots.filter((s) => !s.reservation && !s.closed && s.start > week.now).length;
  $("summary").textContent =
    `${booked.size} ${booked.size === 1 ? "marcado" : "marcados"}, ${free} ${free === 1 ? "livre" : "livres"}` + (paid ? `, ${money(paid)} pagos no Pix` : "");
  $("legend").hidden = !booked.size;

  $("refunds").hidden = !week.refunds_pending.length;
  $("refunds").textContent = week.refunds_pending
    .map((r) => `Devolução de ${money(r.price_cents)} para ${r.nickname} ainda não saiu. O sistema continua tentando; confira o saldo no Mercado Pago.`)
    .join(" ");

  $("hint").hidden = !editing && !moving;
  $("hint").textContent = moving
    ? `Toque no novo horário de ${moving.nickname}. Você pode trocar de semana. Para desistir, toque em "Cancelar mudança".`
    : "Toque em um horário para abrir ou fechar. Quem já reservou não é afetado.";
  setLabel(
    edit,
    moving ? "x" : editing ? "check" : "lock-open",
    moving ? "Cancelar mudança" : editing ? "Concluir" : "Abrir e fechar",
  );
  edit.setAttribute("aria-pressed", String(editing || !!moving));

  $("tabs").replaceChildren(
    ...days.map((day) => {
      const tab = document.createElement("button");
      tab.className =
        "flex min-h-14 flex-col items-center justify-center rounded-sm leading-tight aria-pressed:bg-ink aria-pressed:text-white";
      tab.setAttribute("aria-pressed", String(day === activeDay));
      tab.setAttribute("aria-label", longDay(day));
      tab.innerHTML = `<span class="text-sm">${weekdayShort(day)}</span><span class="num font-semibold">${dayNumber(day)}</span>`;
      tab.addEventListener("click", () => {
        activeDay = day;
        render();
      });
      return tab;
    }),
  );

  const offset = week.now.slice(-6);
  $("grid").replaceChildren(
    ...days.map((day) => {
      const slots = week.slots.filter((slot) => dayOf(slot.start) === day);
      const column = document.createElement("section");
      column.className = "day";
      column.toggleAttribute("data-active", day === activeDay);
      column.setAttribute("aria-label", longDay(day));

      const title = document.createElement("h2");
      title.className = "mb-3 hidden font-sans! text-lg! font-semibold! tracking-normal! min-[56rem]:block";
      title.textContent = `${weekdayShort(day)} ${dayNumber(day)}`;
      if (day === today) title.classList.add("text-red");
      column.append(title);

      const off = week.days_off.find((d) => d.start_date <= day && day <= d.end_date);
      if (editing) column.append(dayButton(day, off, slots));

      const cells = document.createElement("div");
      cells.className = "cells";
      const entries: [string, HTMLElement][] = slots
        .filter((slot) => !slot.closed)
        .map((slot) => [timeOf(slot.start), slotCell(slot)]);
      if (editing) {
        for (const time of [...closedTimes(slots), ...slots.filter((s) => s.closed).map((s) => timeOf(s.start))]) {
          const start = `${day}T${time}:00${offset}`;
          if (start > week.now) entries.push([time, cell(time, "fechado", "closed", () => toggle(start, true), "lock")]);
        }
      }
      entries.sort(([a], [b]) => a.localeCompare(b));
      cells.append(...entries.map(([, element]) => element));
      if (!entries.length) {
        cells.innerHTML = `<p class="py-2 text-mute">${off ? "Folga" : day < today ? "Sem horários" : "Fechado"}</p>`;
      }
      column.append(cells);
      return column;
    }),
  );
}

/** No modo de edição: folga em um toque, ou volta atrás. */
function dayButton(day: string, off: DayOff | undefined, slots: Slot[]) {
  const button = document.createElement("button");
  button.className = "link with-icon mb-3 py-2 disabled:invisible";
  if (off && off.start_date === off.end_date) {
    setLabel(button, "lock-open", "Abrir o dia");
    button.addEventListener("click", () =>
      run(async () => {
        await api(`/admin/days-off/${off.id}`, "DELETE");
        await reloadDaysOff();
      }, `${longDay(day)} voltou para a agenda.`),
    );
  } else if (off) {
    setLabel(button, "calendar-off", "Ver folga");
    button.addEventListener("click", () => openTab("hours"));
  } else {
    setLabel(button, "lock", "Fechar o dia");
    button.disabled = !slots.some((slot) => !slot.reservation && slot.start > week.now);
    button.addEventListener("click", () =>
      run(async () => {
        const outside = await api<Outside[]>("/admin/days-off", "POST", { start_date: day, end_date: day });
        warnOutside(outside);
        await reloadDaysOff();
      }, `Folga em ${longDay(day)}.`),
    );
  }
  return button;
}

function openSlot(slot: Slot) {
  selected = slot;
  const booking = slot.reservation;
  const past = slot.start < week.now;
  $("slot-title").textContent = booking ? booking.nickname! : past ? "Anotar atendimento" : "Horário livre";
  const rows: [string, string][] = [
    [longDay(dayOf(slot.start)), `${timeOf(booking?.start ?? slot.start)} às ${timeOf(booking?.end ?? slot.end)}`],
  ];
  if (booking) {
    rows.push([booking.service_name, money(booking.price_cents)]);
    if (booking.phone) rows.push(["WhatsApp", phoneLabel(booking.phone)]);
    rows.push(["Pagamento", booking.paid ? "Pago no Pix" : "Cobrar no local"]);
  }
  $("slot-details").replaceChildren(
    ...rows.flatMap(([term, value]) => {
      const dt = document.createElement("dt");
      const dd = document.createElement("dd");
      dt.textContent = term;
      dd.textContent = value;
      dd.className = "num text-right font-semibold";
      return [dt, dd];
    }),
  );
  bookForm.reset();
  bookForm.hidden = !!booking;
  $("book-weeks").hidden = past;
  $("book-submit").textContent = past ? "Anotar" : "Marcar horário";
  $("slot-close").hidden = !!booking || past;
  $("slot-move").hidden = !booking || past;
  const chat = $<HTMLAnchorElement>("slot-whatsapp");
  chat.hidden = !booking?.phone;
  if (booking?.phone) chat.href = whatsappTo(booking.phone, booking.nickname!, booking.start);
  const missed = $("slot-missed");
  missed.hidden = !booking || !past;
  setLabel(missed, booking?.status === "no_show" ? "check" : "user-round-x", booking?.status === "no_show" ? "Veio, sim" : "Não veio");
  const cancel = $("slot-cancel");
  const cancelable = booking?.status === "confirmed" && (!past || booking.paid);
  cancel.hidden = !cancelable;
  cancel.dataset.sure = "";
  setLabel(cancel, booking?.paid ? "undo-2" : "x", booking?.paid ? "Cancelar e devolver o Pix" : "Cancelar reserva");
  const keep = $("slot-keep");
  keep.hidden = !cancelable || !booking.paid;
  keep.dataset.sure = "";
  setLabel(keep, "x", "Cancelar sem devolver");
  bookForm.service_id.replaceChildren(
    ...services.filter((s) => s.active).map((s) => new Option(`${s.name}, ${money(s.price_cents)}`, String(s.id))),
  );
  slotSheet.showModal();
}

function setMoving(booking: Booking | null) {
  moving = booking;
  editing = false;
  render();
}

bookForm.phone.addEventListener("change", () => (bookForm.phone.value = tidyPhone(bookForm.phone.value)));
bookForm.addEventListener("submit", (event) => {
  event.preventDefault();
  const data = new FormData(bookForm);
  const nickname = String(data.get("nickname"));
  slotSheet.close();
  run(async () => {
    const { failed } = await api<{ failed: string[] }>("/admin/reservations", "POST", {
      service_id: Number(data.get("service_id")),
      weeks: Number(data.get("weeks")),
      start: selected.start,
      nickname,
      phone: data.get("phone") || null,
    });
    const missed = failed.map((start) => `${dayNumber(dayOf(start))}/${start.slice(5, 7)}`);
    say(
      missed.length
        ? `${nickname} marcado, menos em ${missed.join(", ")}: o horário está fechado ou ocupado.`
        : `${nickname} ${selected.start < week.now ? "anotado" : "marcado"}.`,
    );
  });
});
$("slot-close").addEventListener("click", () => {
  slotSheet.close();
  toggle(selected.start, false);
});
$("slot-missed").addEventListener("click", () => {
  slotSheet.close();
  const { code, status, nickname } = selected.reservation!;
  const came = status === "no_show";
  run(
    () => api(`/admin/reservations/${code}/attendance`, "POST", { came }),
    came ? `${nickname} voltou para a contagem de serviços feitos.` : `Falta anotada. ${nickname} saiu da contagem de serviços feitos.`,
  );
});
$("slot-move").addEventListener("click", () => {
  slotSheet.close();
  setMoving(selected.reservation);
});
function onSecondTap(button: HTMLElement, action: () => void) {
  button.addEventListener("click", () => {
    if (button.dataset.sure) return action();
    button.dataset.sure = "1";
    button.textContent = "Toque de novo para confirmar";
  });
}
function cancelBooking(refund: boolean) {
  slotSheet.close();
  run(async () => {
    const path = `/admin/reservations/${selected.reservation!.code}/cancel`;
    const { status } = await api<{ status: string }>(path, "POST", { refund });
    say(
      status === "refunded" ? "Reserva cancelada e Pix devolvido."
      : status === "refund_pending" ? "Reserva cancelada. A devolução do Pix está em andamento."
      : "Reserva cancelada.",
    );
  });
}
onSecondTap($("slot-cancel"), () => cancelBooking(true));
onSecondTap($("slot-keep"), () => cancelBooking(false));

edit.addEventListener("click", () => {
  if (moving) return setMoving(null);
  editing = !editing;
  render();
});

for (const button of document.querySelectorAll("[data-dismiss]")) {
  button.addEventListener("click", () => button.closest("dialog")!.close());
}
$("previous").addEventListener("click", () => load(addDays(week.week, -7)).catch(fail));
$("next").addEventListener("click", () => load(addDays(week.week, 7)).catch(fail));

interface Done {
  today: number;
  week: number;
  month: number;
  total: number;
  month_by_service: { name: string; count: number }[];
}

async function loadDone() {
  const done = await api<Done>("/admin/services/done");
  const boxes: [string, number][] = [["Hoje", done.today], ["Na semana", done.week], ["No mês", done.month], ["Desde o começo", done.total]];
  $("done").replaceChildren(
    ...boxes.map(([label, count]) => {
      const box = document.createElement("div");
      box.className = "flex flex-col-reverse justify-end gap-1 bg-paper py-4 pr-4";
      box.innerHTML = `<dt class="text-mute">${label}</dt><dd class="num font-display text-4xl leading-none">${count}</dd>`;
      return box;
    }),
  );
  $("done-services").textContent = done.month_by_service.length
    ? `Neste mês: ${done.month_by_service.map((s) => `${s.name} ${s.count}`).join(", ")}.`
    : "Conta sozinho: cada reserva entra aqui depois que o horário termina.";
}

function renderServices() {
  $("services").replaceChildren(...services.map(serviceForm));
}

function serviceForm(service?: Service) {
  const form = document.createElement("form");
  form.className = "grid grid-cols-2 items-end gap-4 border-t-[1.5px] border-ink pt-5 sm:grid-cols-[1fr_8rem_8rem_auto]";
  form.innerHTML = `
    <label class="col-span-2 grid gap-2 font-semibold sm:col-span-1">Nome<input class="field font-normal" name="name" required minlength="2" maxlength="60" /></label>
    <label class="grid gap-2 font-semibold">Preço em R$<input class="field font-normal" name="price" type="number" min="1" step="0.01" required /></label>
    <label class="grid gap-2 font-semibold">Horários<input class="field font-normal" name="slots" type="number" min="1" max="8" value="1" required /></label>
    <button class="btn col-span-2 sm:col-span-1"><svg class="icon" aria-hidden="true"><use href="#i-check"></use></svg>Salvar</button>
    <label class="col-span-full flex items-center gap-3"><input class="size-5" name="active" type="checkbox" checked /> Aparece no site</label>`;
  const field = (name: string) => form.elements.namedItem(name) as HTMLInputElement;
  if (service) {
    field("name").value = service.name;
    field("price").value = (service.price_cents / 100).toFixed(2);
    field("slots").value = String(service.slots);
    field("active").checked = service.active;
  }
  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    const body = {
      name: field("name").value,
      price_cents: Math.round(Number(field("price").value) * 100),
      slots: Number(field("slots").value),
      active: field("active").checked,
    };
    try {
      if (service) await api(`/admin/services/${service.id}`, "PUT", body);
      else await api("/admin/services", "POST", body);
      services = await api<Service[]>("/admin/services");
      renderServices();
      say(`${body.name} salvo.`);
    } catch (error) {
      fail(error);
    }
  });
  return form;
}
$("add-service").addEventListener("click", () => {
  const form = serviceForm();
  $("services").append(form);
  form.querySelector("input")!.focus();
});

function openTab(name: string) {
  for (const tab of document.querySelectorAll<HTMLElement>("[data-tab]")) {
    tab.setAttribute("aria-pressed", String(tab.dataset.tab === name));
    $(`tab-${tab.dataset.tab}`).hidden = tab.dataset.tab !== name;
  }
  if (name === "services") loadDone().catch(fail);
}
for (const tab of document.querySelectorAll<HTMLElement>("[data-tab]")) {
  tab.addEventListener("click", () => openTab(tab.dataset.tab!));
}

async function start() {
  try {
    await load();
    services = await api<Service[]>("/admin/services");
    renderServices();
    await loadHours();
    await loadAlerts();
    show(true);
    if (!services.length) say("Cadastre os serviços para o site começar a receber reservas.");
  } catch (error) {
    show(false);
    if (!(error instanceof ApiError && error.status === 401)) {
      $("login-error").textContent = (error as Error).message;
      $("login-error").hidden = false;
    }
  }
}

$<HTMLFormElement>("login-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  const form = event.currentTarget as HTMLFormElement;
  $("login-error").hidden = true;
  try {
    const fields = new FormData(form);
    const credentials = new URLSearchParams({
      username: String(fields.get("username")),
      password: String(fields.get("password")),
    });
    const { access_token } = await api<{ access_token: string }>("/auth/login", "POST", credentials);
    saveToken(access_token);
    form.reset();
    await start();
  } catch (error) {
    $("login-error").textContent = (error as Error).message;
    $("login-error").hidden = false;
  }
});
$("logout").addEventListener("click", async () => {
  await turnOff().catch(() => {});
  clearToken();
  show(false);
});

setInterval(() => {
  if (!document.hidden && !$("panel").hidden && !document.querySelector("dialog[open]")) {
    load(week.week).catch(() => {});
  }
}, 15_000);
start();
