import { api, ApiError, type Payment, type Reservation, type Service } from "./api";
import { icon } from "./icons";
import { slideIn } from "./motion";
import { openReservation, resumeReservation } from "./checkout";
import {
  addDays, dayNumber, dayOf, longDay, minutes, money, relativeDay, timeOf, weekdayShort, weekDays, weekLabel,
} from "./format";

interface Config {
  services: Service[];
  slot_minutes: number;
  hold_minutes: number;
  pix_minutes: number;
  payment: Payment;
}
interface Week {
  week: string;
  today: string;
  last_week: string | null;
  next_free: string | null;
  slots: { start: string; end: string; free: boolean }[];
}

const $ = <T extends HTMLElement>(id: string) => document.getElementById(id) as T;
const servicesBox = $("services");
const tabs = $("day-tabs");
const grid = $("week-grid");
const notice = $("agenda-notice");
const previous = $<HTMLButtonElement>("week-previous");
const next = $<HTMLButtonElement>("week-next");

let config: Config;
let service: Service;
let week: Week;
let activeDay = "";
let request = 0;

function say(message: string) {
  notice.textContent = message;
  notice.hidden = !message;
}

function renderServices() {
  servicesBox.replaceChildren(
    ...config.services.map((item, index) => {
      const label = document.createElement("label");
      label.className =
        "group grid cursor-pointer grid-cols-[auto_1fr_auto] items-center gap-x-4 border-t-[1.5px] border-ink py-4 " +
        "transition-colors has-checked:text-alert has-focus-visible:outline-3 has-focus-visible:outline-red sm:py-5";
      const input = document.createElement("input");
      Object.assign(input, { type: "radio", name: "service", className: "sr-only", checked: index === 0 });
      input.addEventListener("change", () => {
        service = item;
        say("");
        renderWeek();
      });
      const name = document.createElement("span");
      name.className = "font-display text-2xl leading-none tracking-tight sm:text-4xl";
      name.textContent = item.name;
      const price = document.createElement("span");
      price.className = "num text-xl font-semibold sm:text-2xl";
      price.textContent = money(item.price_cents);
      const detail = document.createElement("span");
      detail.className = "col-start-2 text-mute group-has-checked:text-alert";
      detail.textContent = minutes(item.slots * config.slot_minutes);
      const choice = document.createElement("span");
      choice.className = "choice row-span-2 self-center";
      choice.append(icon("check"));
      label.append(input, choice, name, price, detail);
      return label;
    }),
  );
}

/** Um serviço longo precisa de vários horários livres em sequência. */
function fits(index: number) {
  const run = Array.from({ length: service.slots }, (_, i) => week.slots[index + i]);
  return run.every((slot, i) => slot?.free && (i === 0 || slot.start === run[i - 1].end));
}

function renderWeek() {
  $("week-label").textContent = weekLabel(week.week);
  previous.disabled = week.week <= week.today;
  next.disabled = !week.last_week || week.week >= week.last_week;

  const days = weekDays(week.week).filter((day) => day >= week.today); // o que passou não ajuda o cliente
  const times = [...new Set(week.slots.map((slot) => timeOf(slot.start)))].sort();
  const open = week.slots.map((slot, index) => ({ ...slot, fits: fits(index) }));
  const free = (day: string) => open.filter((slot) => slot.fits && dayOf(slot.start) === day).length;
  if (!days.includes(activeDay)) activeDay = days.find(free) ?? days.find((day) => day >= week.today) ?? days[0];

  $("week-empty").hidden = open.some((slot) => slot.fits);
  grid.style.setProperty("--rows", String(times.length));

  tabs.replaceChildren(
    ...days.map((day) => {
      const tab = document.createElement("button");
      const count = free(day);
      tab.type = "button";
      tab.className =
        "flex min-h-16 flex-col items-center justify-center rounded-sm leading-tight aria-pressed:bg-ink aria-pressed:text-on-ink " +
        (count ? "" : "text-mute");
      tab.setAttribute("aria-pressed", String(day === activeDay));
      tab.setAttribute("aria-label", `${longDay(day)}, ${count} livres`);
      tab.innerHTML = `<span class="text-sm">${weekdayShort(day)}</span><span class="num text-lg font-semibold">${dayNumber(day)}</span>`;
      tab.addEventListener("click", () => {
        const direction = day.localeCompare(activeDay);
        activeDay = day;
        renderWeek();
        slideIn(grid, direction);
      });
      return tab;
    }),
  );

  grid.replaceChildren(
    ...days.map((day) => {
      const column = document.createElement("section");
      column.className = "day";
      column.toggleAttribute("data-active", day === activeDay);
      column.setAttribute("aria-label", longDay(day));
      const title = document.createElement("h3");
      title.className = "mb-3 hidden border-t-[1.5px] border-ink pt-3 font-sans! text-base! tracking-normal! min-[56rem]:block";
      title.innerHTML = `<span class="block font-normal">${weekdayShort(day)}</span><span class="num block pt-1 font-display text-3xl">${dayNumber(day)}</span>`;
      if (day === week.today) title.classList.add("text-alert");
      const list = document.createElement("div");
      list.className = "day-slots";
      const slots = open.filter((slot) => dayOf(slot.start) === day);
      for (const slot of slots) {
        const button = document.createElement("button");
        button.type = "button";
        button.className = "slot";
        button.textContent = timeOf(slot.start);
        button.style.setProperty("--row", String(times.indexOf(timeOf(slot.start)) + 1));
        button.disabled = !slot.fits;
        const label = slot.fits ? "livre" : slot.free ? `sem tempo para ${service.name}` : "ocupado";
        button.setAttribute("aria-label", `${timeOf(slot.start)}, ${label}`);
        if (slot.free && !slot.fits) button.title = `Não há tempo seguido para ${service.name}`;
        button.addEventListener("click", () => pick(slot.start, button));
        list.append(button);
      }
      if (!slots.length) {
        const empty = document.createElement("p");
        empty.className = "col-span-full row-span-full py-2 text-mute";
        empty.textContent = "Sem horários";
        list.append(empty);
      }
      column.append(title, list);
      return column;
    }),
  );
}

async function loadWeek(start?: string) {
  const current = ++request;
  const data = await api<Week>(`/week${start ? `?start=${start}` : ""}`);
  if (current !== request) return; // o cliente já pediu outra semana
  week = data;
  renderWeek();
  const free = $("next-free");
  free.textContent = week.next_free
    ? `${relativeDay(dayOf(week.next_free), week.today)}, ${timeOf(week.next_free)}`
    : "agenda cheia por enquanto";
}

const refresh = () => loadWeek(week.week).catch(() => {});

async function pick(start: string, button: HTMLButtonElement) {
  say("");
  button.disabled = true;
  button.setAttribute("aria-busy", "true");
  try {
    const reservation = await api<Reservation>("/reservations", "POST", { service_id: service.id, start });
    openReservation(reservation, config, refresh);
  } catch (error) {
    say((error as ApiError).message);
  }
  await refresh();
}

const go = (days: number) => () => {
  say("");
  loadWeek(addDays(week.week, days)).then(() => slideIn(grid, days)).catch((error) => say(error.message));
};
previous.addEventListener("click", go(-7));
next.addEventListener("click", go(7));

try {
  config = await api<Config>("/config");
  document.documentElement.dataset.payment = config.payment === "none" ? "none" : "pix";
  $("rules").textContent =
    `Ao tocar em um horário, ele fica seguro para você por ${config.hold_minutes} minutos. ` +
    (config.payment === "none" ? "" : `Depois de gerar o Pix, são ${config.pix_minutes} minutos para pagar.`);
  if (config.services.length) {
    service = config.services[0];
    renderServices();
    await loadWeek();
    $("agenda-body").hidden = false;
    // Outras pessoas estão marcando ao mesmo tempo.
    setInterval(() => document.hidden || document.querySelector("dialog[open]") || refresh(), 20_000);
  } else {
    $("next-free").textContent = "em breve";
    say("A agenda ainda não foi aberta.");
  }
  await resumeReservation(config, () => week && refresh());
} catch (error) {
  document.documentElement.dataset.payment ??= "pix";
  $("next-free").textContent = "indisponível agora";
  say((error as ApiError).message);
}
