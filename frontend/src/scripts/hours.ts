// Aba Horários: os ajustes que montam a agenda sozinhos.
import { api } from "./api";
import { longDay } from "./format";
import { setLabel } from "./icons";
import { fail, reloadWeek, say, warnOutside } from "./panel";

interface WorkDay {
  weekday: number;
  works: boolean;
  opens: string;
  closes: string;
}
interface Schedule {
  slot_minutes: number;
  weeks_visible: number;
  lunch_start: string | null;
  lunch_end: string | null;
  days: WorkDay[];
  days_off: { id: number; start_date: string; end_date: string }[];
}
type Outside = { nickname: string; start: string }[];

const DAYS = ["Segunda", "Terça", "Quarta", "Quinta", "Sexta", "Sábado", "Domingo"];
const $ = <T extends HTMLElement>(id: string) => document.getElementById(id) as T;
const form = $<HTMLFormElement>("hours-form");
const offForm = $<HTMLFormElement>("off-form");
const field = (name: string) => form.elements.namedItem(name) as HTMLInputElement;
const toMinutes = (time: string) => Number(time.slice(0, 2)) * 60 + Number(time.slice(3, 5));

$("work-days").innerHTML = DAYS.map(
  (day, index) => `
    <div class="rule-row">
      <label class="flex min-h-12 cursor-pointer items-center gap-3 font-semibold"><input class="size-5" type="checkbox" name="works-${index}" />${day}</label>
      <div class="times">
        <input class="field" type="time" name="opens-${index}" aria-label="${day}, começo" />
        <span>às</span>
        <input class="field" type="time" name="closes-${index}" aria-label="${day}, fim" />
      </div>
      <p class="count num"></p>
    </div>`,
).join("");

/** A mesma conta do servidor, para mostrar quantos clientes cabem antes de salvar. */
function countSlots(opens: string, closes: string) {
  const step = Number(new FormData(form).get("slot_minutes"));
  const lunch = field("has_lunch").checked && field("lunch_start").value && field("lunch_end").value;
  const from = lunch ? toMinutes(field("lunch_start").value) : 0;
  const to = lunch ? toMinutes(field("lunch_end").value) : 0;
  let count = 0;
  let cursor = toMinutes(opens);
  while (step && cursor + step <= toMinutes(closes)) {
    if (cursor < to && cursor + step > from) {
      cursor = to;
    } else {
      count++;
      cursor += step;
    }
  }
  return count;
}

function refresh() {
  document.querySelectorAll("#work-days .rule-row").forEach((row, index) => {
    const works = field(`works-${index}`).checked;
    row.toggleAttribute("data-off", !works);
    const opens = field(`opens-${index}`);
    const closes = field(`closes-${index}`);
    opens.required = closes.required = works;
    const count = opens.value && closes.value ? countSlots(opens.value, closes.value) : 0;
    const text = row.querySelector(".count")!;
    text.textContent = count ? `${count} ${count === 1 ? "horário" : "horários"}` : "Não cabe nenhum horário";
    text.classList.toggle("bad", !count);
  });
  const lunch = field("has_lunch").checked;
  $("lunch-times").hidden = !lunch;
  field("lunch_start").required = field("lunch_end").required = lunch;
}
form.addEventListener("input", refresh);

export async function loadHours() {
  const data = await api<Schedule>("/admin/schedule");
  for (const day of data.days) {
    field(`works-${day.weekday}`).checked = day.works;
    field(`opens-${day.weekday}`).value = day.opens.slice(0, 5);
    field(`closes-${day.weekday}`).value = day.closes.slice(0, 5);
  }
  field("has_lunch").checked = !!data.lunch_start;
  field("lunch_start").value = data.lunch_start?.slice(0, 5) ?? "12:00";
  field("lunch_end").value = data.lunch_end?.slice(0, 5) ?? "13:00";
  form.querySelector<HTMLInputElement>(`[name="slot_minutes"][value="${data.slot_minutes}"]`)!.checked = true;
  form.querySelector<HTMLInputElement>(`[name="weeks_visible"][value="${data.weeks_visible}"]`)!.checked = true;
  refresh();
  renderDaysOff(data.days_off);
}

export async function reloadDaysOff() {
  renderDaysOff((await api<Schedule>("/admin/schedule")).days_off);
}

function renderDaysOff(list: Schedule["days_off"]) {
  $("days-off").replaceChildren(
    ...list.map((off) => {
      const item = document.createElement("li");
      item.className = "flex items-center justify-between gap-4 border-b border-line py-2";
      const text = document.createElement("span");
      text.className = "font-semibold";
      text.textContent =
        off.start_date === off.end_date ? longDay(off.start_date) : `${longDay(off.start_date)} até ${longDay(off.end_date)}`;
      const remove = document.createElement("button");
      remove.className = "link with-icon shrink-0 py-3";
      setLabel(remove, "x", "Tirar");
      remove.setAttribute("aria-label", `Tirar a folga de ${text.textContent}`);
      remove.addEventListener("click", async () => {
        remove.disabled = true;
        try {
          await api(`/admin/days-off/${off.id}`, "DELETE");
          say("Folga retirada. Os horários voltaram para a agenda.");
        } catch (error) {
          fail(error);
        }
        await reloadDaysOff().catch(fail);
        reloadWeek();
      });
      item.append(text, remove);
      return item;
    }),
  );
}

form.addEventListener("submit", async (event) => {
  event.preventDefault();
  const data = new FormData(form);
  const lunch = field("has_lunch").checked;
  const button = form.querySelector<HTMLButtonElement>("button.btn")!;
  button.disabled = true;
  try {
    const outside = await api<Outside>("/admin/schedule", "PUT", {
      slot_minutes: Number(data.get("slot_minutes")),
      weeks_visible: Number(data.get("weeks_visible")),
      lunch_start: lunch ? data.get("lunch_start") : null,
      lunch_end: lunch ? data.get("lunch_end") : null,
      days: DAYS.map((_, weekday) => ({
        weekday,
        works: field(`works-${weekday}`).checked,
        opens: field(`opens-${weekday}`).value || "08:00",
        closes: field(`closes-${weekday}`).value || "18:00",
      })),
    });
    say("Horários salvos. A agenda já mudou.");
    warnOutside(outside);
    reloadWeek();
  } catch (error) {
    fail(error);
  }
  button.disabled = false;
});

const dateField = (name: string) => offForm.elements.namedItem(name) as HTMLInputElement;
dateField("start_date").addEventListener("change", () => {
  const { value } = dateField("start_date");
  dateField("end_date").min = value;
  if (dateField("end_date").value < value) dateField("end_date").value = value;
});
offForm.addEventListener("submit", async (event) => {
  event.preventDefault();
  try {
    const outside = await api<Outside>("/admin/days-off", "POST", {
      start_date: dateField("start_date").value,
      end_date: dateField("end_date").value,
    });
    offForm.reset();
    say("Folga adicionada.");
    warnOutside(outside);
    await reloadDaysOff();
    reloadWeek();
  } catch (error) {
    fail(error);
  }
});
