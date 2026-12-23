// Ajustar um dia só: não atender, outro horário ou um horário a mais.
import { api } from "./api";
import { hoursFields, hoursLabel, type Hours } from "./day-hours";
import { dayOf, dayTitle, longDay, timeOf } from "./format";
import { reloadDaysOff } from "./hours";
import { $, fail, say } from "./ui";
import { type Day, type Outside, reload, toggleSlot, warnOutside, week } from "./week";

interface DayBody {
  mode: Day["mode"];
  hours?: Hours | null;
  by_hand?: { start: string; open: boolean }[];
}

const sheet = $<HTMLDialogElement>("day-sheet");
const form = $<HTMLFormElement>("day-form");
const extra = $<HTMLFormElement>("extra-form");
const fields = hoursFields($("day-hours"));
const STANDARD: Hours = { opens: "08:00", closes: "18:00", lunch_start: null, lunch_end: null };
let day: Day;

const setText = (id: string, text: string) => ($(id).querySelector("span")!.textContent = text);

function expand(id: "day" | "extra", open: boolean) {
  (id === "day" ? form : extra).hidden = !open;
  $(id === "day" ? "day-other" : "day-extra").setAttribute("aria-expanded", String(open));
}

export function openDay(target: Day) {
  day = target;
  const closed = !day.hours;
  $("day-title").textContent = dayTitle(day.day);
  $("day-now").textContent = closed ? "Você não atende neste dia." : `Você atende das ${hoursLabel(day.hours!)}.`;
  $("day-usual").hidden = day.mode === "usual";
  setText("day-usual", day.mode === "off" ? "Voltar a atender neste dia" : "Voltar ao horário de sempre");
  $("day-off").hidden = closed;
  setText("day-other", closed ? "Atender só em alguns horários" : "Atender em outro horário");
  fields.set(day.hours ?? STANDARD);
  extra.reset();
  expand("day", false);
  expand("extra", false);
  sheet.showModal();
}

async function change(target: string, body: DayBody, done: string, undoing = false) {
  try {
    const { before, outside } = await api<{ before: DayBody; outside: Outside[] }>(`/admin/days/${target}`, "PUT", body);
    sheet.close();
    if (outside.length || undoing) warnOutside(outside);
    say(done, { undo: undoing ? undefined : () => change(target, before, "Desfeito. O dia voltou como estava.", true) });
    await reloadDaysOff();
  } catch (error) {
    return fail(error); // a janela continua aberta para corrigir
  }
  await reload();
}

$("day-off").addEventListener("click", () => change(day.day, { mode: "off" }, `Folga em ${longDay(day.day)}.`));
$("day-usual").addEventListener("click", () => change(day.day, { mode: "usual" }, `${dayTitle(day.day)} voltou ao normal.`));
$("day-other").addEventListener("click", () => expand("day", form.hidden));
$("day-extra").addEventListener("click", () => expand("extra", extra.hidden));

form.addEventListener("submit", (event) => {
  event.preventDefault();
  if (!fields.filled()) return say("Preencha todos os horários.", { failed: true });
  change(day.day, { mode: "hours", hours: fields.get() }, "Horário deste dia mudado.");
});
extra.addEventListener("submit", (event) => {
  event.preventDefault();
  const time = String(new FormData(extra).get("time"));
  sheet.close();
  // Usa o fuso que a API mandou, não o do aparelho.
  const start = `${day.day}T${time}:00${week.now.slice(-6)}`;
  const existing = week.slots.find((s) => dayOf(s.start) === day.day && timeOf(s.start) === time);
  if (existing && !existing.closed) return void say(`${time} já está na agenda.`, { failed: true });
  toggleSlot(start, true);
});
