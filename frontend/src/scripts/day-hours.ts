// Os campos de começo, fim e pausa. Servem para a semana normal e para um dia só.
import { el } from "./ui";

export interface Hours {
  opens: string;
  closes: string;
  lunch_start: string | null;
  lunch_end: string | null;
}

const short = (time: string) => time.slice(0, 5);

export const hoursLabel = (h: Hours) =>
  `${short(h.opens)} às ${short(h.closes)}${h.lunch_start ? `, pausa ${short(h.lunch_start)} às ${short(h.lunch_end!)}` : ""}`;

function timeField(label: string) {
  const input = el("input", "field");
  input.type = "time";
  input.setAttribute("aria-label", label);
  return input;
}

/** Monta os campos dentro de `container`. `name` entra na descrição para leitores de tela. */
export function hoursFields(container: HTMLElement, name = "") {
  const [opens, closes, lunchStart, lunchEnd] = ["Começo", "Fim", "Começo da pausa", "Fim da pausa"].map((label) =>
    timeField(name ? `${label}, ${name}` : label),
  );
  const pause = el("input");
  pause.type = "checkbox";
  const lunch = el("div", "times appear", lunchStart, el("span", "", "às"), lunchEnd);
  container.classList.add("hours", "appear");
  container.replaceChildren(
    el("div", "times", opens, el("span", "", "às"), closes),
    el("label", "check", pause, "Paro no meio, para o almoço ou outra coisa"),
    lunch,
  );
  const refresh = () => {
    lunch.hidden = !pause.checked;
  };
  pause.addEventListener("change", refresh);
  return {
    get: (): Hours => ({
      opens: opens.value,
      closes: closes.value,
      lunch_start: pause.checked ? lunchStart.value : null,
      lunch_end: pause.checked ? lunchEnd.value : null,
    }),
    set(hours: Hours) {
      opens.value = short(hours.opens);
      closes.value = short(hours.closes);
      pause.checked = !!hours.lunch_start;
      lunchStart.value = short(hours.lunch_start ?? "12:00");
      lunchEnd.value = short(hours.lunch_end ?? "13:00");
      refresh();
    },
    filled: () => !!(opens.value && closes.value && (!pause.checked || (lunchStart.value && lunchEnd.value))),
  };
}
