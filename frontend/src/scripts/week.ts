// A Agenda: no celular um dia por vez, no computador a semana inteira.
import { api } from "./api";
import { openDay } from "./day";
import { hoursLabel, type Hours } from "./day-hours";
import { addDays, capital, dayNumber, dayOf, dayTitle, longDay, money, timeOf, weekdayShort, weekDays, weekLabel } from "./format";
import { icon } from "./icons";
import { highlight, slideIn } from "./motion";
import { loadReminders } from "./reminders";
import { openSlot } from "./slot";
import { $, button, el, fail, openTab, say } from "./ui";

export interface Booking {
  code: string;
  status: string;
  nickname: string | null;
  phone: string | null;
  service_name: string;
  services: string[];
  price_cents: number;
  due_cents: number;
  start: string;
  end: string;
  paid: boolean;
  regular_id: number | null;
}
export interface Slot {
  start: string;
  end: string;
  closed: boolean;
  reservation: Booking | null;
}
export interface Day {
  day: string;
  mode: "usual" | "off" | "hours";
  hours: Hours | null;
}
interface Week {
  week: string;
  now: string;
  slot_minutes: number;
  slots: Slot[];
  days: Day[];
  refunds_pending: { nickname: string; price_cents: number; start: string }[];
}
/** Reserva que ficou fora dos horários depois de uma mudança. */
export interface Outside {
  code: string;
  nickname: string;
  phone: string | null;
  start: string;
}
type Moving = Pick<Booking, "code" | "nickname">;

export let week: Week;
let activeDay = "";
let moving: Moving | null = null;
let request = 0;
let earlierOpen = false;
let shown = new Map<string, string>(); // o que cada horário mostrava, para destacar o que mudou

export async function load(start?: string, direction = 0) {
  const current = ++request;
  const data = await api<Week>(`/admin/week${start ? `?start=${start}` : ""}`);
  if (current !== request) return;
  week = data;
  render(direction);
}
export const reload = () => Promise.all([load(week?.week), loadReminders()]).catch(fail);

/** Roda uma ação, avisa o resultado e atualiza a agenda. */
export async function run(action: () => Promise<unknown>, done?: string, undo?: () => void) {
  try {
    await action();
    if (done) say(done, { undo });
  } catch (error) {
    fail(error);
  }
  await reload();
}

export function toggleSlot(start: string, open: boolean) {
  const set = (value: boolean) => api("/admin/slots", "PUT", { start, open: value });
  const label = `${timeOf(start)} ${open ? "aberto" : "fechado"}.`;
  return run(() => set(open), label, () => run(() => set(!open), "Desfeito."));
}

export function whatsappTo(phone: string, message: string) {
  return `https://wa.me/${phone}?text=${encodeURIComponent(message)}`;
}

/** Quem precisa ser avisado. Fica na tela até o dono dizer que resolveu. */
export function warnOutside(outside: Outside[]) {
  $("warn").hidden = !outside.length;
  if (!outside.length) return;
  $("warn-text").textContent =
    outside.length === 1 ? "Um cliente já tinha marcado. Avise ou mude o horário:" : `${outside.length} clientes já tinham marcado. Avise ou mude os horários:`;
  $("warn-list").replaceChildren(
    ...outside.map((o) => {
      const when = `${longDay(dayOf(o.start))}, às ${timeOf(o.start)}`;
      const actions = el("div", "mt-2 grid gap-2 sm:flex");
      if (o.phone) {
        const link = el("a", "btn btn-whatsapp min-h-12", icon("whatsapp"), "Avisar");
        link.target = "_blank";
        link.rel = "noopener";
        link.href = whatsappTo(o.phone, `Oi, ${o.nickname}! Não vou conseguir te atender ${when}. Podemos marcar outro horário?`);
        actions.append(link);
      }
      const row = el("li", "border-t border-line py-3", el("strong", "", o.nickname), el("span", "num block text-mute", when), actions);
      actions.append(
        button("btn btn-line min-h-12", "Mudar horário", "calendar-sync", () => {
          row.remove();
          $("warn").hidden = !$("warn-list").childElementCount;
          startMoving(o);
        }),
      );
      return row;
    }),
  );
  openTab("agenda");
}
$("warn-close").addEventListener("click", () => ($("warn").hidden = true));

export function startMoving(booking: Moving | null) {
  moving = booking;
  openTab("agenda");
  render();
}
$("hint-cancel").addEventListener("click", () => startMoving(null));

function cell(slot: Slot, kind: string, title: string, options: { detail?: string; tag?: string; symbol?: string; action?: () => void }) {
  const element = el("button", `cell ${kind}`, timeOf(slot.start));
  element.type = "button";
  element.dataset.start = slot.start;
  element.disabled = !options.action;
  const text = el("span", "", el("b", "", title));
  if (options.detail) text.append(el("small", "", options.detail));
  const tag = el("span", "tag with-icon", options.tag ?? "");
  if (options.symbol) tag.prepend(icon(options.symbol));
  element.append(text, tag);
  element.title = [title, options.detail, options.tag].filter(Boolean).join(", ");
  if (options.action) element.addEventListener("click", options.action);
  return element;
}

function slotCell(slot: Slot) {
  const booking = slot.reservation;
  const past = slot.start < week.now;
  if (!booking) {
    if (moving) {
      const { code } = moving;
      return cell(slot, slot.closed ? "closed" : "free", slot.closed ? "Fechado" : "Mudar para cá", {
        symbol: slot.closed ? "lock" : "check",
        action: slot.closed || past ? undefined : () => {
          startMoving(null);
          run(() => api(`/admin/reservations/${code}/move`, "POST", { start: slot.start }), "Horário mudado.");
        },
      });
    }
    if (slot.closed) {
      return cell(slot, "closed", "Fechado", { tag: past ? "" : "Abrir", symbol: "lock", action: past ? undefined : () => toggleSlot(slot.start, true) });
    }
    return cell(slot, "free", past ? "Ninguém marcou" : "Livre", { symbol: "plus", action: () => openSlot(slot) });
  }
  const action = moving ? undefined : () => openSlot(slot);
  if (booking.status === "no_show") {
    return cell(slot, "missed", booking.nickname!, { detail: "Não veio", symbol: "user-round-x", action });
  }
  if (booking.status !== "confirmed") return cell(slot, "held", "Marcando agora", { detail: "Um cliente está no site", symbol: "hourglass" });
  return cell(slot, "booked", booking.nickname!, {
    detail: booking.service_name,
    tag: booking.due_cents > 0 ? money(booking.due_cents) : "Pago",
    symbol: booking.due_cents > 0 ? undefined : "check",
    action,
  });
}

const bookingsOf = (slots: Slot[]) => [
  ...new Map(slots.filter((s) => s.reservation?.status === "confirmed").map((s) => [s.reservation!.code, s.reservation!])).values(),
];
const slotsOf = (day: string) => week.slots.filter((slot) => dayOf(slot.start) === day);

function dayTab(day: Day, today: string) {
  const count = bookingsOf(slotsOf(day.day)).length;
  const closed = !day.hours;
  const tab = el(
    "button",
    `day-tab${day.day === today ? " today" : ""}`,
    el("small", "", weekdayShort(day.day)),
    el("strong", "", dayNumber(day.day)),
    el("small", "", count ? String(count) : closed ? "folga" : "–"),
  );
  tab.type = "button";
  tab.setAttribute("aria-pressed", String(day.day === activeDay));
  tab.setAttribute("aria-label", `${longDay(day.day)}, ${closed ? "fechado, " : ""}${count === 1 ? "1 marcado" : `${count} marcados`}`);
  tab.addEventListener("click", () => {
    const direction = day.day.localeCompare(activeDay);
    activeDay = day.day;
    earlierOpen = false;
    render(direction);
  });
  return tab;
}

function dayColumn(day: Day, today: string) {
  const slots = slotsOf(day.day);
  const booked = bookingsOf(slots);
  const free = slots.filter((s) => !s.reservation && !s.closed && s.start > week.now).length;
  const total = booked.reduce((sum, b) => sum + b.price_cents, 0);

  const column = el("section", "day");
  column.toggleAttribute("data-active", day.day === activeDay);
  column.setAttribute("aria-label", longDay(day.day));

  const title = el("h2", day.day === today ? "text-alert" : "");
  title.append(el("span", "long", dayTitle(day.day)), el("span", "short", `${capital(weekdayShort(day.day))} ${dayNumber(day.day)}`));
  const counts = [booked.length && `${booked.length} ${booked.length === 1 ? "marcado" : "marcados"}`, free && `${free} ${free === 1 ? "livre" : "livres"}`, total && money(total)];
  const head = el("div", "day-head", title);
  const info = el("div");
  head.append(info);
  if (day.mode === "hours") info.append(el("p", "", `Só neste dia: ${hoursLabel(day.hours!)}`));
  const nothing = day.day < today ? "Ninguém marcou" : day.hours ? "Nenhum horário livre" : "Você não atende neste dia";
  info.append(el("p", "", counts.filter(Boolean).join(" · ") || nothing));
  if (day.day >= today && !moving) {
    const adjust = button("btn btn-line", "", "sliders-horizontal", () => openDay(day));
    adjust.append("Ajustar dia");
    adjust.setAttribute("aria-label", `Ajustar ${longDay(day.day)}`);
    head.append(adjust);
  }
  column.append(head);

  // Quem ocupa dois horários aparece uma vez só.
  const visible = slots.filter((slot, i) => !slot.reservation || slot.reservation.code !== slots[i - 1]?.reservation?.code);
  const isEarlier = (slot: Slot) => day.day === today && (slot.reservation?.end ?? slot.end) <= week.now;
  const earlier = moving ? [] : visible.filter(isEarlier);
  if (earlier.length) {
    const details = el("details", "earlier", el("summary", "", "Mais cedo"), el("div", "cells", ...earlier.map(slotCell)));
    details.open = earlierOpen;
    details.addEventListener("toggle", () => (earlierOpen = details.open));
    column.append(details);
  }
  column.append(el("div", "cells", ...visible.filter((slot) => !isEarlier(slot)).map(slotCell)));
  return column;
}

/** Contorna o que mudou desde a última vez, inclusive reserva nova que chegou sozinha. */
function showChanges() {
  const before = shown;
  shown = new Map(
    week.slots.map((s) => [s.start, [s.closed, s.reservation?.code, s.reservation?.status, s.reservation?.service_name].join()]),
  );
  if (!week.slots.some((s) => before.has(s.start))) return; // outra semana
  const changed = [...shown].filter(([start, state]) => before.get(start) !== state).map(([start]) => start);
  if (changed.length > 4) return; // o dia inteiro mudou: destacar tudo não ajuda
  for (const start of changed) {
    const element = document.querySelector(`[data-start="${start}"]`);
    if (element) highlight(element);
  }
}

function render(direction = 0) {
  const today = dayOf(week.now);
  const days = weekDays(week.week);
  if (!days.includes(activeDay)) activeDay = days.includes(today) ? today : days[0];
  $("week-label").textContent = weekLabel(week.week);
  $("to-today").hidden = days.includes(today);

  $("refunds").hidden = !week.refunds_pending.length;
  $("refunds").textContent = week.refunds_pending
    .map((r) => `A devolução de ${money(r.price_cents)} para ${r.nickname} ainda não saiu. O sistema continua tentando; confira o saldo no Mercado Pago.`)
    .join(" ");

  $("hint").hidden = !moving;
  $("tab-agenda").toggleAttribute("data-moving", !!moving);
  $("hint-text").textContent = moving ? `Escolha o novo horário de ${moving.nickname}. Pode ser em outro dia ou semana.` : "";

  $("tabs").replaceChildren(...week.days.map((day) => dayTab(day, today)));
  $("grid").replaceChildren(...week.days.map((day) => dayColumn(day, today)));
  if (direction) slideIn($("grid"), direction);
  showChanges();
}

$("previous").addEventListener("click", () => load(addDays(week.week, -7), -1).catch(fail));
$("next").addEventListener("click", () => load(addDays(week.week, 7), 1).catch(fail));
$("to-today").addEventListener("click", () => load(undefined, week.week > dayOf(week.now) ? -1 : 1).catch(fail));
