// A janela de um horário: marcar alguém, ou cuidar de quem já marcou.
import { api, type ApiError, type Service } from "./api";
import { dayOf, dayTitle, longDay, money, phoneLabel, shortDate, tidyPhone, timeOf } from "./format";
import { reloadRegulars } from "./hours";
import { setLabel } from "./icons";
import { services } from "./services";
import { $, el, fail, onSecondTap, say } from "./ui";
import { type Again, type Booking, run, type Slot, startAgain, startMoving, toggleSlot, week, whatsappTo } from "./week";

const sheet = $<HTMLDialogElement>("slot-sheet");
const bookForm = $<HTMLFormElement>("book-form");
const servicesForm = $<HTMLFormElement>("services-form");
const fixForm = $<HTMLFormElement>("fix-form");
let selected: Slot;

function page(open: HTMLElement) {
  for (const part of [$("slot-main"), servicesForm, fixForm]) part.hidden = part !== open;
  sheet.scrollTop = 0;
}

export function openSlot(slot: Slot, client?: Again) {
  selected = slot;
  const booking = slot.reservation;
  const past = slot.start < week.now;
  $("slot-title").textContent = booking ? booking.nickname! : past ? "Anotar atendimento" : "Marcar cliente";
  $("slot-when").textContent =
    `${dayTitle(dayOf(slot.start))}, ${timeOf(booking?.start ?? slot.start)} às ${timeOf(booking?.end ?? slot.end)}`;
  $("slot-details").hidden = !booking;
  if (booking) showDetails(booking);

  bookForm.reset();
  bookForm.hidden = !!booking;
  $("book-repeat").hidden = past;
  $("book-submit").textContent = past ? "Anotar" : "Marcar horário";
  // O primeiro serviço cadastrado costuma ser o corte, o mais pedido.
  const offered = services.filter((s) => s.active).sort((a, b) => a.id - b.id);
  (bookForm.elements.namedItem("service_id") as HTMLSelectElement).replaceChildren(
    ...offered.map((s) => new Option(`${s.name}, ${money(s.price_cents)}`, String(s.id))),
  );
  if (client) {
    (bookForm.elements.namedItem("nickname") as HTMLInputElement).value = client.nickname ?? "";
    (bookForm.elements.namedItem("phone") as HTMLInputElement).value = client.phone ? phoneLabel(client.phone) : "";
    const same = offered.find((s) => client.services.includes(s.name));
    if (same) (bookForm.elements.namedItem("service_id") as HTMLSelectElement).value = String(same.id);
  }
  $("slot-close").hidden = !!booking || past;

  const chat = $<HTMLAnchorElement>("slot-whatsapp");
  chat.hidden = !booking?.phone;
  if (booking?.phone) {
    chat.href = whatsappTo(booking.phone, `Oi, ${booking.nickname}! É sobre o seu horário de ${longDay(dayOf(booking.start))}, às ${timeOf(booking.start)}.`);
  }
  const confirmed = booking?.status === "confirmed";
  const missed = booking?.status === "no_show";
  $("slot-services").hidden = !confirmed;
  $("slot-move").hidden = !confirmed || past;
  $("slot-missed").hidden = !booking || !past;
  $("slot-again").hidden = !booking || !past;
  $("slot-fix").hidden = !booking;
  const before = (booking?.missed ?? 0) - (missed ? 1 : 0);
  $("slot-missed-before").hidden = before < 1;
  $("slot-missed-before").querySelector("span")!.textContent = `Já faltou ${before} ${before === 1 ? "vez" : "vezes"}`;
  setLabel($("slot-missed"), missed ? "check" : "user-round-x", missed ? "Veio, sim" : "Não veio");

  const cancelable = confirmed && (!past || booking.paid);
  const danger: [string, boolean, string, string][] = [
    ["slot-cancel", cancelable, booking?.paid ? "undo-2" : "x", booking?.paid ? "Cancelar e devolver o Pix" : booking?.regular_id ? "Cancelar só este dia" : "Cancelar reserva"],
    ["slot-keep", cancelable && booking.paid, "x", "Cancelar sem devolver"],
    ["slot-stop", confirmed && !!booking.regular_id, "repeat", "Parar de repetir"],
  ];
  for (const [id, visible, symbol, label] of danger) {
    $(id).hidden = !visible;
    $(id).dataset.sure = "";
    setLabel($(id), symbol, label);
  }
  page($("slot-main"));
  if (!sheet.open) sheet.showModal();
}

function showDetails(booking: Booking) {
  const due = booking.due_cents;
  const pay = !booking.paid ? `${money(due)}${booking.end <= week.now ? "" : ", cobrar na hora"}`
    : due > 0 ? `Falta ${money(due)}, cobrar na hora`
    : due < 0 ? `Pago. Troco de ${money(-due)}`
    : `${money(booking.price_cents)}, já pago`;
  const rows: [string, string][] = [["Serviço", booking.service_name], ["Valor", pay]];
  if (booking.phone) rows.push(["WhatsApp", phoneLabel(booking.phone)]);
  if (booking.regular_id) rows.push(["Repete", "Cliente fixo"]);
  $("slot-details").replaceChildren(
    ...rows.flatMap(([term, value]) => [el("dt", "text-mute", term), el("dd", "num text-right font-semibold", value)]),
  );
}

// O que o cliente vai fazer. Marcar mais de um soma os preços.

const checked = () => new FormData(servicesForm).getAll("service").map(Number);
const priceOf = (ids: number[]) => services.filter((s) => ids.includes(s.id)).reduce((sum, s) => sum + s.price_cents, 0);

function serviceOption(service: Service, current: string[]) {
  const input = el("input");
  input.type = "checkbox";
  input.name = "service";
  input.value = String(service.id);
  input.checked = current.includes(service.name);
  return el("label", "check", input, el("span", "", service.name), el("span", "num flex-none! text-mute", money(service.price_cents)));
}

function refreshTotal() {
  const booking = selected.reservation!;
  const total = priceOf(checked());
  const paid = booking.price_cents - booking.due_cents;
  const rows: [string, number][] = [["Total", total]];
  if (paid) rows.push(["Já pago", paid], [total >= paid ? "Falta cobrar" : "Troco", Math.abs(total - paid)]);
  $("services-total").replaceChildren(
    ...rows.flatMap(([term, cents]) => [el("dt", "", term), el("dd", "num text-right font-semibold", money(cents))]),
  );
  servicesForm.querySelector<HTMLButtonElement>("button.btn")!.disabled = !checked().length;
}
servicesForm.addEventListener("change", refreshTotal);

$("slot-services").addEventListener("click", () => {
  const current = selected.reservation!.services;
  const list = services.filter((s) => s.active || current.includes(s.name));
  $("services-options").replaceChildren(...list.map((s) => serviceOption(s, current)));
  refreshTotal();
  page(servicesForm);
});
$("services-back").addEventListener("click", () => page($("slot-main")));
servicesForm.addEventListener("submit", (event) => {
  event.preventDefault();
  const { code, nickname } = selected.reservation!;
  const service_ids = checked();
  sheet.close();
  run(async () => {
    const { fits } = await api<{ fits: boolean }>(`/admin/reservations/${code}/services`, "POST", { service_ids });
    say(fits ? `Serviço de ${nickname} mudado.` : "Serviço mudado, mas ele demora mais e o próximo horário já está ocupado.");
  });
});

// Corrigir nome ou WhatsApp

const fixField = (name: string) => fixForm.elements.namedItem(name) as HTMLInputElement;
$("slot-fix").addEventListener("click", () => {
  const booking = selected.reservation!;
  fixField("nickname").value = booking.nickname!;
  fixField("phone").value = booking.phone ? phoneLabel(booking.phone) : "";
  $("fix-regular").hidden = !booking.regular_id;
  $("fix-error").hidden = true;
  page(fixForm);
});
$("fix-back").addEventListener("click", () => page($("slot-main")));
fixField("phone").addEventListener("change", () => (fixField("phone").value = tidyPhone(fixField("phone").value)));
fixForm.addEventListener("submit", async (event) => {
  event.preventDefault();
  try {
    await api(`/admin/reservations/${selected.reservation!.code}/client`, "PUT", {
      nickname: fixField("nickname").value,
      phone: fixField("phone").value || null,
    });
  } catch (error) {
    if ((error as ApiError).status === 401) return fail(error);
    $("fix-error").textContent = (error as Error).message; // a janela continua aberta para corrigir
    $("fix-error").hidden = false;
    return;
  }
  sheet.close();
  run(reloadRegulars, "Dados corrigidos.");
});
$("slot-again").addEventListener("click", () => {
  sheet.close();
  startAgain(selected.reservation!);
});

// Marcar

const phone = bookForm.elements.namedItem("phone") as HTMLInputElement;
phone.addEventListener("change", () => (phone.value = tidyPhone(phone.value)));
bookForm.addEventListener("submit", async (event) => {
  event.preventDefault();
  const submit = $<HTMLButtonElement>("book-submit").closest("button")!;
  const data = new FormData(bookForm);
  const nickname = String(data.get("nickname"));
  const { start } = selected;
  const past = start < week.now;
  let failed: string[];
  submit.disabled = true;
  try {
    ({ failed } = await api<{ failed: string[] }>("/admin/reservations", "POST", {
      service_id: Number(data.get("service_id")),
      every_weeks: past ? 0 : Number(data.get("every_weeks")),
      start,
      nickname,
      phone: data.get("phone") || null,
    }));
  } catch (error) {
    return fail(error); // a janela continua aberta, com o que já foi digitado
  } finally {
    submit.disabled = false;
  }
  sheet.close();
  run(reloadRegulars, failed.length ? `${nickname} marcado. Ficou sem vaga em ${failed.map(shortDate).join(", ")}.` : `${nickname} ${past ? "anotado" : "marcado"}.`);
});

// Cuidar da reserva

$("slot-close").addEventListener("click", () => {
  sheet.close();
  toggleSlot(selected.start, false);
});
$("slot-missed").addEventListener("click", () => {
  sheet.close();
  const { code, status, nickname } = selected.reservation!;
  const set = (came: boolean) => api(`/admin/reservations/${code}/attendance`, "POST", { came });
  const came = status === "no_show";
  run(() => set(came), came ? `${nickname} veio.` : `Falta de ${nickname} anotada.`, () => run(() => set(!came), "Desfeito."));
});
$("slot-move").addEventListener("click", () => {
  sheet.close();
  startMoving(selected.reservation);
});
function cancel(refund: boolean) {
  sheet.close();
  const { code, nickname } = selected.reservation!;
  const undo = () => run(() => api(`/admin/reservations/${code}/restore`, "POST"), `${nickname} voltou para a agenda.`);
  run(async () => {
    const { status } = await api<{ status: string }>(`/admin/reservations/${code}/cancel`, "POST", { refund });
    say(
      status === "refunded" ? "Reserva cancelada e Pix devolvido."
      : status === "refund_pending" ? "Reserva cancelada. A devolução do Pix está em andamento."
      : `Reserva de ${nickname} cancelada.`,
      { undo: status === "canceled" ? undo : undefined }, // Pix devolvido não tem volta
    );
  });
}
onSecondTap($("slot-cancel"), () => cancel(true));
onSecondTap($("slot-keep"), () => cancel(false));
onSecondTap($("slot-stop"), () => {
  sheet.close();
  const { regular_id, nickname } = selected.reservation!;
  run(async () => {
    await api(`/admin/regulars/${regular_id}`, "DELETE");
    await reloadRegulars();
  }, `${nickname} não é mais cliente fixo. Os próximos horários estão livres.`);
});
