// Lembretes para quem vem amanhã. O dono envia pelo próprio WhatsApp, sem custo.
import { barbearia } from "../barbearia";
import { api } from "./api";
import { timeOf } from "./format";
import { icon } from "./icons";
import { $, el, fail } from "./ui";
import { whatsappTo } from "./week";

interface Reminder {
  code: string;
  nickname: string;
  phone: string | null;
  service_name: string;
  start: string;
  sent: boolean;
}

const sheet = $<HTMLDialogElement>("reminders-sheet");
let list: Reminder[] = [];

export async function loadReminders() {
  list = await api<Reminder[]>("/admin/reminders");
  render();
}

const message = (r: Reminder) =>
  `Oi, ${r.nickname}! Passando para lembrar do seu horário amanhã, às ${timeOf(r.start)}, na ${barbearia.nome}. Se não puder vir, me avise por aqui.`;

function render() {
  const missing = list.filter((r) => r.phone && !r.sent).length;
  $("reminders").hidden = !missing;
  $("reminders").querySelector("span")!.textContent = `Lembrar ${missing} ${missing === 1 ? "cliente" : "clientes"} de amanhã`;
  $("reminders-list").replaceChildren(
    ...list.map((r) => {
      const item = el("li", "row", el("span", "num font-semibold", `${timeOf(r.start)}  ${r.nickname}`, el("small", "", r.service_name)));
      if (!r.phone) {
        item.append(el("span", "text-mute", "Sem WhatsApp"));
        return item;
      }
      const link = el("a", `btn min-h-12 px-4 ${r.sent ? "btn-line" : "btn-whatsapp"}`, icon(r.sent ? "check" : "whatsapp"), r.sent ? "Lembrado" : "Lembrar");
      link.target = "_blank";
      link.rel = "noopener";
      link.href = whatsappTo(r.phone, message(r));
      link.addEventListener("click", async () => {
        try {
          await api(`/admin/reservations/${r.code}/reminded`, "POST");
          await loadReminders();
        } catch (error) {
          fail(error);
        }
      });
      item.append(link);
      return item;
    }),
  );
}
$("reminders").addEventListener("click", () => sheet.showModal());
