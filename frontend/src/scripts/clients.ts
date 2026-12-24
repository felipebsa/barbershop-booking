// Procurar um cliente: quando ele vem, quando veio e se faltou.
import { api } from "./api";
import { dayOf, longDay, phoneLabel, timeOf } from "./format";
import { icon } from "./icons";
import { $, el, fail } from "./ui";
import { showBooking } from "./week";

interface Found {
  code: string;
  nickname: string;
  phone: string | null;
  service_name: string;
  start: string;
  past: boolean;
  missed: boolean;
}

const HINT = "Digite pelo menos 2 letras. Aparecem os próximos horários e as últimas visitas.";
const field = $<HTMLInputElement>("client-search");
const status = $("client-status");
let timer = 0;
let request = 0;

function row(found: Found) {
  const when = `${longDay(dayOf(found.start))}, às ${timeOf(found.start)}`;
  const line = el(
    "button",
    "row w-full text-left",
    el("span", "font-semibold", found.nickname, el("small", "num", when), el("small", "num", [found.service_name, found.phone && phoneLabel(found.phone)].filter(Boolean).join(" · "))),
    el("span", `with-icon ${found.missed ? "text-alert" : found.past ? "text-mute" : "font-semibold"}`, found.missed ? "Não veio" : found.past ? "Já veio" : "Vai vir", icon("chevron-right")),
  );
  line.type = "button";
  line.addEventListener("click", () => showBooking(found.code, found.start).catch(fail));
  return el("li", "", line);
}

async function search() {
  const text = field.value.trim();
  const current = ++request;
  if (text.length < 2) {
    $("client-list").replaceChildren();
    status.textContent = HINT;
    return;
  }
  try {
    const list = await api<Found[]>(`/admin/clients?q=${encodeURIComponent(text)}`);
    if (current !== request) return; // já digitou outra coisa
    $("client-list").replaceChildren(...list.map(row));
    const full = list.filter((r) => r.past).length === 20 || list.filter((r) => !r.past).length === 10;
    status.textContent = !list.length ? `Ninguém com “${text}”.` : full ? "Mostrando só os mais próximos. Escreva mais do nome para achar outros." : "";
  } catch (error) {
    fail(error);
  }
}
field.addEventListener("input", () => {
  clearTimeout(timer);
  timer = window.setTimeout(search, 250);
});
document.querySelector("[data-tab=clients]")!.addEventListener("click", search); // a agenda pode ter mudado
status.textContent = HINT;
