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
  missed: number; // quantas vezes este WhatsApp já faltou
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
  canceled_by_client: { nickname: string; start: string; at: string }[];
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
/** Dados para marcar de novo quem já veio, sem digitar tudo outra vez. */
export type Again = Pick<Booking, "nickname" | "phone" | "services">;

export let week: Week;
let activeDay = "";
let moving: Moving | null = null;
let again: Again | null = null;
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

/** Abre a agenda no dia de uma reserva e mostra a janela dela. */
export async function showBooking(code: string, start: string) {
  startMoving(null);
  activeDay = dayOf(start);
  earlierOpen = true;
  await load(activeDay);
  const slot = week.slots.find((s) => s.reservation?.code === code);
  if (slot) openSlot(slot);
}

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
  again = null;
  openTab("agenda");
  render();
}
/** Escolher um horário livre para quem já é cliente. Começa em hoje, não na semana antiga. */
export function startAgain(client: Again) {
  moving = null;
  again = client;
  openTab("agenda");
  activeDay = "";
  load().catch(fail);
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
    if (again) {
      const client = again;
      if (past || slot.closed) return cell(slot, slot.closed ? "closed" : "empty", slot.closed ? "Fechado" : "Já passou", {});
      return cell(slot, "free", "Marcar aqui", {
        symbol: "check",
        action: () => {
          startMoving(null);
          openSlot(slot, client);
        },
      });
    }
    if (slot.closed) {
      return cell(slot, "closed", "Fechado", { tag: past ? "" : "Abrir", symbol: "lock", action: past ? undefined : () => toggleSlot(slot.start, true) });
    }
    return cell(slot, past ? "empty" : "free", past ? "Ninguém marcou" : "Livre", { symbol: "plus", action: () => openSlot(slot) });
  }
  const action = moving || again ? undefined : () => openSlot(slot);
  if (booking.status === "no_show") {
    return cell(slot, "missed", booking.nickname!, { detail: "Não veio", symbol: "user-round-x", action });
  }
  if (booking.status !== "confirmed") return cell(slot, "held", "Marcando agora", { detail: "Um cliente está no site", symbol: "hourglass" });
  return cell(slot, booking.end <= week.now ? "done" : "booked", booking.nickname!, {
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
    `day-tab${day.day === today ? " today" : day.day < today ? " past" : ""}`,
    el("small", "", weekdayShort(day.day)),
    el("strong", "", dayNumber(day.day)),
    el("small", "", count ? String(count) : closed ? "folga" : "–"),
  );
  tab.type = "button";
  tab.setAttribute("aria-pressed", String(day.day === activeDay));
  tab.setAttribute("aria-label", `${longDay(day.day)}, ${day.day < today ? "já passou, " : closed ? "fechado, " : ""}${count === 1 ? "1 marcado" : `${count} marcados`}`);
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
  const past = day.day < today;
  const missed = new Set(slots.filter((s) => s.reservation?.status === "no_show").map((s) => s.reservation!.code)).size;
  const total = booked.reduce((sum, b) => sum + b.price_cents, 0);

  const column = el("section", "day");
  column.toggleAttribute("data-active", day.day === activeDay);
  column.toggleAttribute("data-past", past);
  column.setAttribute("aria-label", longDay(day.day));

  const title = el("h2", day.day === today ? "text-alert" : "");
  title.append(el("span", "long", dayTitle(day.day)), el("span", "short", `${capital(weekdayShort(day.day))} ${dayNumber(day.day)}`));
  const kind = past ? "atendido" : "marcado";
  const counts = [booked.length && `${booked.length} ${kind}${booked.length === 1 ? "" : "s"}`, missed && `${missed} ${missed === 1 ? "falta" : "faltas"}`, free && `${free} ${free === 1 ? "livre" : "livres"}`, total && money(total)];
  const head = el("div", "day-head", title);
  const info = el("div");
  head.append(info);
  if (past) info.append(el("p", "with-icon font-semibold", icon("check"), "Já passou"));
  if (day.mode === "hours") info.append(el("p", "", `Só neste dia: ${hoursLabel(day.hours!)}`));
  const nothing = day.day < today ? "Ninguém marcou" : day.hours ? "Nenhum horário livre" : "Você não atende neste dia";
  info.append(el("p", "", counts.filter(Boolean).join(" · ") || nothing));
  if (!past && !moving && !again) {
    const adjust = button("btn btn-line", "", "sliders-horizontal", () => openDay(day));
    adjust.append("Ajustar dia");
    adjust.setAttribute("aria-label", `Ajustar ${longDay(day.day)}`);
    head.append(adjust);
  }
  column.append(head);

  // Quem ocupa dois horários aparece uma vez só.
  const visible = slots.filter((slot, i) => !slot.reservation || slot.reservation.code !== slots[i - 1]?.reservation?.code);
  const isEarlier = (slot: Slot) => day.day === today && (slot.reservation?.end ?? slot.end) <= week.now;
  if (past) {
    // Primeiro quem veio. Os vazios ficam guardados, para anotar quem foi atendido sem marcar.
    column.append(el("div", "cells", ...visible.filter((s) => s.reservation).map(slotCell)));
    const empty = visible.filter((s) => !s.reservation && !s.closed);
    if (empty.length && !moving && !again) {
      column.append(el("details", "earlier mt-2", el("summary", "", "Anotar em um horário vazio"), el("div", "cells", ...empty.map(slotCell))));
    }
    return column;
  }
  const earlier = moving || again ? [] : visible.filter(isEarlier);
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

  const choosing = moving ?? again;
  $("hint").hidden = !choosing;
  $("tab-agenda").toggleAttribute("data-moving", !!choosing);
  $("hint-text").textContent = choosing ? `Escolha o ${moving ? "novo " : ""}horário de ${choosing.nickname}. Pode ser em outro dia ou semana.` : "";
  showCanceled();

  $("tabs").replaceChildren(...week.days.map((day) => dayTab(day, today)));
  $("grid").replaceChildren(...week.days.map((day) => dayColumn(day, today)));
  if (direction) slideIn($("grid"), direction);
  showChanges();
}

// Quem desmarcou pelo site. Some quando o dono diz que viu, e volta só se outro desmarcar.
const SEEN = "desmarcados-vistos";
function showCanceled() {
  const list = week.canceled_by_client.filter((c) => c.at > (localStorage.getItem(SEEN) ?? ""));
  $("canceled").hidden = !list.length;
  $("canceled-list").replaceChildren(
    ...list.slice(0, 3).map((c) => el("li", "", `${c.nickname} desmarcou ${longDay(dayOf(c.start))}, às ${timeOf(c.start)}.`)),
    ...(list.length > 3 ? [el("li", "text-mute", `E mais ${list.length - 3}.`)] : []),
  );
}
$("canceled-close").addEventListener("click", () => {
  localStorage.setItem(SEEN, week.canceled_by_client[0]?.at ?? "");
  showCanceled();
});

$("previous").addEventListener("click", () => load(addDays(week.week, -7), -1).catch(fail));
$("next").addEventListener("click", () => load(addDays(week.week, 7), 1).catch(fail));
$("to-today").addEventListener("click", () => load(undefined, week.week > dayOf(week.now) ? -1 : 1).catch(fail));
