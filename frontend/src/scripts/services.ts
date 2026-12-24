// Serviços e preços, e a contagem do que já foi feito.
import { api, type Service } from "./api";
import { money } from "./format";
import { icon } from "./icons";
import { $, el, saveWith } from "./ui";

interface Done {
  today: number;
  week: number;
  month: number;
  total: number;
  today_cents: number;
  week_cents: number;
  month_cents: number;
  total_cents: number;
  month_by_service: { name: string; count: number }[];
}

export let services: Service[] = [];

export async function loadServices() {
  services = await api<Service[]>("/admin/services");
  $("services").replaceChildren(...services.map(serviceForm));
}

export async function loadDone() {
  const done = await api<Done>("/admin/services/done");
  const boxes: [string, number, number][] = [
    ["Hoje", done.today, done.today_cents],
    ["Na semana", done.week, done.week_cents],
    ["No mês", done.month, done.month_cents],
    ["Desde o começo", done.total, done.total_cents],
  ];
  $("done").replaceChildren(
    ...boxes.map(([label, count, cents]) =>
      el(
        "div",
        "flex flex-col-reverse justify-end gap-1 bg-paper py-4 pr-4",
        el("dd", "num font-semibold", money(cents)),
        el("dt", "text-mute", label),
        el("dd", "num font-display text-4xl leading-none", String(count)),
      ),
    ),
  );
  $("done-services").textContent = done.month_by_service.length
    ? `Neste mês: ${done.month_by_service.map((s) => `${s.name} ${s.count}`).join(", ")}.`
    : "Conta sozinho: cada reserva entra aqui depois que o horário termina.";
}

function serviceForm(service?: Service) {
  const form = el("form", "grid grid-cols-2 items-end gap-4 border-t-[1.5px] border-ink pt-5 sm:grid-cols-[1fr_8rem_11rem_auto]");
  form.innerHTML = `
    <label class="col-span-2 grid gap-2 font-semibold sm:col-span-1">Nome<input class="field font-normal" name="name" required minlength="2" maxlength="60" /></label>
    <label class="grid gap-2 font-semibold">Preço em R$<input class="field font-normal" name="price" type="number" inputmode="decimal" min="1" step="0.01" required /></label>
    <label class="grid gap-2 font-semibold">Ocupa<select class="field font-normal" name="slots">${Array.from({ length: 8 }, (_, i) => `<option value="${i + 1}">${i + 1} ${i ? "horários" : "horário"}</option>`).join("")}</select></label>
    <button class="btn col-span-2 sm:col-span-1"></button>
    <label class="check col-span-full"><input name="active" type="checkbox" checked />Aparece no site</label>`;
  form.querySelector("button")!.append(icon("check"), "Salvar");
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
    const saved = await saveWith(form.querySelector("button")!, "Salvar", async () => {
      await api(service ? `/admin/services/${service.id}` : "/admin/services", service ? "PUT" : "POST", body);
      services = await api<Service[]>("/admin/services");
    });
    if (saved && !service) await loadServices();
  });
  return form;
}
$("add-service").addEventListener("click", () => {
  const form = serviceForm();
  $("services").append(form);
  form.querySelector("input")!.focus();
});
