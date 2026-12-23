// Avisos de reserva nova neste aparelho.
import { api } from "./api";
import { setLabel } from "./icons";
import { fail, say } from "./ui";

const button = document.getElementById("alerts") as HTMLButtonElement;
const help = document.getElementById("alerts-help") as HTMLDialogElement;
const supported = "serviceWorker" in navigator && "PushManager" in window && "Notification" in window;
// O iPad novo se apresenta como Mac, por isso a segunda conta.
const apple = /iPhone|iPad/.test(navigator.userAgent) || (navigator.userAgent.includes("Mac") && navigator.maxTouchPoints > 1);

const subscription = async () =>
  supported ? ((await (await navigator.serviceWorker.getRegistration("/"))?.pushManager.getSubscription()) ?? null) : null;

function show(on: boolean) {
  setLabel(button, on ? "bell-ring" : "bell", on ? "Avisos ligados" : "Avisar neste aparelho");
  button.setAttribute("aria-pressed", String(on));
}

export async function loadAlerts() {
  button.hidden = !supported && !apple;
  show(supported && Notification.permission === "granted" && !!(await subscription()));
}

async function turnOn() {
  if (!supported) return help.showModal(); // iPhone fora da tela de início
  if ((await Notification.requestPermission()) !== "granted") {
    return say("O navegador está bloqueando os avisos. Libere as notificações deste site nas configurações dele.", { failed: true });
  }
  await navigator.serviceWorker.register("/avisos.js");
  const { pushManager } = await navigator.serviceWorker.ready;
  const { public_key } = await api<{ public_key: string }>("/admin/devices/key");
  // Uma inscrição antiga pode ser de outra chave, e o navegador recusaria a nova.
  await (await pushManager.getSubscription())?.unsubscribe();
  const fresh = await pushManager.subscribe({ userVisibleOnly: true, applicationServerKey: public_key });
  try {
    await api("/admin/devices", "POST", fresh.toJSON());
  } catch (error) {
    await fresh.unsubscribe();
    throw error;
  }
  show(true);
  say("Avisos ligados. Mandamos um de teste para este aparelho.");
}

/** Também roda ao sair do painel: aparelho sem login não recebe nome de cliente. */
export async function turnOff() {
  const current = await subscription();
  if (!current) return;
  await api("/admin/devices", "DELETE", { endpoint: current.endpoint }).catch(() => {});
  await current.unsubscribe();
  show(false);
}

button.addEventListener("click", async () => {
  button.disabled = true;
  try {
    if (button.getAttribute("aria-pressed") === "true") {
      await turnOff();
      say("Avisos desligados neste aparelho.");
    } else {
      await turnOn();
    }
  } catch (error) {
    if (error instanceof DOMException) say("Não deu para ligar os avisos neste navegador. Tente pelo Chrome.", { failed: true });
    else fail(error);
  }
  button.disabled = false;
});
