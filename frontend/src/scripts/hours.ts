// Aba Ajustes: a semana normal, folgas e clientes fixos.
import { api } from "./api";
import { hoursFields, hoursLabel, type Hours } from "./day-hours";
import { longDay, shortDate } from "./format";
import { $, button, el, fail, onSecondTap, saveWith, say } from "./ui";
import { type Outside, reload, warnOutside } from "./week";
import { setLabel } from "./icons";

interface WorkDay extends Hours {
  weekday: number;
  works: boolean;
}
interface Schedule {
  slot_minutes: number;
  weeks_visible: number;
  days: WorkDay[];
  days_off: { id: number; start_date: string; end_date: string }[];
}
interface Regular {
  id: number;
  nickname: string;
  weekday: number;
  starts: string;
  every_weeks: number;
  skipped: string[];
}

const DAYS = ["Segunda", "Terça", "Quarta", "Quinta", "Sexta", "Sábado", "Domingo"];
const form = $<HTMLFormElement>("hours-form");
const offForm = $<HTMLFormElement>("off-form");
const save = $<HTMLButtonElement>("hours-save");
const changed = (value: boolean) => save.disabled || setLabel(save, "check", value ? "Salvar mudanças" : "Salvar");

/** Uma linha por dia. Os campos só aparecem quando o dono quer mudar. */
const rows = DAYS.map((name) => {
  const works = el("input");
  works.type = "checkbox";
  const summary = el("small");
  const label = el("span", "", name, summary);
  const box = el("div");
  const fields = hoursFields(box, name);
  const edit = button("link px-2 py-3 font-semibold", "Mudar", "clock", () => {
    box.hidden = !box.hidden;
    edit.setAttribute("aria-expanded", String(!box.hidden));
  });
  edit.classList.add("with-icon");
  edit.setAttribute("aria-label", `Mudar horário de ${name}`);
  const everyDay = button("link with-icon justify-self-start py-2 font-semibold", "Usar este horário em todos os dias", "copy", () => {
    const hours = fields.get();
    rows.forEach((row) => row.works.checked && row.fields.set(hours));
    rows.forEach((row) => row.refresh());
    changed(true);
  });
  box.append(everyDay);
  box.hidden = true;
  const refresh = () => {
    summary.textContent = works.checked ? hoursLabel(fields.get()) : "Não atendo";
    edit.hidden = !works.checked;
    if (!works.checked) box.hidden = true;
  };
  const row = el("div", "row", el("label", "check", works, label), edit, box);
  $("work-days").append(row);
  return { name, works, fields, refresh };
});
form.addEventListener("input", () => {
  rows.forEach((row) => row.refresh());
  changed(true);
});

export async function loadHours() {
  const data = await api<Schedule>("/admin/schedule");
  for (const day of data.days) {
    const row = rows[day.weekday];
    row.works.checked = day.works;
    row.fields.set(day);
    row.refresh();
  }
  form.querySelector<HTMLInputElement>(`[name="slot_minutes"][value="${data.slot_minutes}"]`)!.checked = true;
  form.querySelector<HTMLInputElement>(`[name="weeks_visible"][value="${data.weeks_visible}"]`)!.checked = true;
  changed(false);
  renderDaysOff(data.days_off);
  await reloadRegulars();
}

form.addEventListener("submit", async (event) => {
  event.preventDefault();
  const empty = rows.find((row) => row.works.checked && !row.fields.filled());
  if (empty) return say(`${empty.name}: preencha todos os horários.`, { failed: true });
  const data = new FormData(form);
  await saveWith(save, "Salvar", async () => {
    const outside = await api<Outside[]>("/admin/schedule", "PUT", {
      slot_minutes: Number(data.get("slot_minutes")),
      weeks_visible: Number(data.get("weeks_visible")),
      days: rows.map((row, weekday) => {
        const hours = row.fields.get();
        // Dia sem atendimento pode estar com campo vazio, e o servidor ignora estes horários.
        return { weekday, works: row.works.checked, ...(row.works.checked ? hours : { opens: "08:00", closes: "18:00" }) };
      }),
    });
    if (outside.length) warnOutside(outside);
    await reload();
  });
});

// Folgas

export async function reloadDaysOff() {
  renderDaysOff((await api<Schedule>("/admin/schedule")).days_off);
}

function renderDaysOff(list: Schedule["days_off"]) {
  $("days-off").replaceChildren(
    ...list.map((off) => {
      const text = off.start_date === off.end_date ? longDay(off.start_date) : `${longDay(off.start_date)} até ${longDay(off.end_date)}`;
      const remove = button("link with-icon py-3", "Tirar", "x", async () => {
        remove.disabled = true;
        try {
          await api(`/admin/days-off/${off.id}`, "DELETE");
          say("Folga retirada. Os horários voltaram para a agenda.", {
            undo: async () => {
              try {
                const { start_date, end_date } = off;
                const outside = await api<Outside[]>("/admin/days-off", "POST", { start_date, end_date });
                say("Desfeito. A folga voltou.");
                if (outside.length) warnOutside(outside);
                await reloadDaysOff();
                await reload();
              } catch (error) {
                fail(error);
              }
            },
          });
          await reloadDaysOff();
          await reload();
        } catch (error) {
          remove.disabled = false;
          fail(error);
        }
      });
      remove.setAttribute("aria-label", `Tirar a folga de ${text}`);
      return el("li", "row", el("span", "font-semibold", text), remove);
    }),
  );
}

const dateField = (name: string) => offForm.elements.namedItem(name) as HTMLInputElement;
dateField("start_date").addEventListener("change", () => {
  const { value } = dateField("start_date");
  dateField("end_date").min = value;
  if (dateField("end_date").value < value) dateField("end_date").value = value;
});
offForm.addEventListener("submit", async (event) => {
  event.preventDefault();
  try {
    const outside = await api<Outside[]>("/admin/days-off", "POST", {
      start_date: dateField("start_date").value,
      end_date: dateField("end_date").value,
    });
    offForm.reset();
    say("Folga adicionada.");
    if (outside.length) warnOutside(outside);
    await reloadDaysOff();
    await reload();
  } catch (error) {
    fail(error);
  }
});

// Clientes fixos

export async function reloadRegulars() {
  const list = await api<Regular[]>("/admin/regulars");
  if (!list.length) {
    $("regulars").replaceChildren(el("li", "text-mute", "Nenhum ainda. Ao marcar um cliente na Agenda, escolha “Toda semana” em Repetir."));
    return;
  }
  $("regulars").replaceChildren(
    ...list.map((regular) => {
      const when = `${DAYS[regular.weekday]} às ${regular.starts.slice(0, 5)}, ${regular.every_weeks === 1 ? "toda semana" : "a cada 2 semanas"}`;
      const text = el("span", "font-semibold", regular.nickname, el("small", "", when));
      if (regular.skipped.length) text.append(el("small", "text-alert!", `Sem vaga em ${regular.skipped.map(shortDate).join(", ")}`));
      const stop = el("button", "link with-icon py-3");
      stop.type = "button";
      setLabel(stop, "x", "Parar");
      stop.setAttribute("aria-label", `Parar de repetir ${regular.nickname}`);
      onSecondTap(stop, async () => {
        try {
          await api(`/admin/regulars/${regular.id}`, "DELETE");
          say(`${regular.nickname} não é mais cliente fixo.`);
          await reloadRegulars();
          await reload();
        } catch (error) {
          fail(error);
        }
      });
      return el("li", "row", text, stop);
    }),
  );
}
