// Colocar o painel na tela do celular, como um aplicativo.
import { $ } from "./ui";

interface InstallEvent extends Event {
  prompt(): Promise<void>;
  userChoice: Promise<{ outcome: "accepted" | "dismissed" }>;
}

const DISMISSED = "painel-sem-dica";
const phone = matchMedia("(pointer: coarse)").matches;
const installed = matchMedia("(display-mode: standalone)").matches || (navigator as { standalone?: boolean }).standalone === true;
const apple = /iPhone|iPad/.test(navigator.userAgent) || (navigator.userAgent.includes("Mac") && navigator.maxTouchPoints > 1);
let ready: InstallEvent | null = null;

function refresh(available = !installed && (phone || !!ready)) {
  $("install").hidden = !available;
  $("install-tip").hidden = !available || !phone || !!localStorage.getItem(DISMISSED);
}

// O Chrome avisa quando dá para instalar com um toque. Nos outros, mostramos os passos.
addEventListener("beforeinstallprompt", (event) => {
  event.preventDefault();
  ready = event as InstallEvent;
  refresh();
});
addEventListener("appinstalled", () => refresh(false));

for (const element of document.querySelectorAll("[data-install]")) {
  element.addEventListener("click", async () => {
    if (ready) {
      const event = ready;
      ready = null; // cada convite só pode ser usado uma vez
      await event.prompt();
      if ((await event.userChoice).outcome === "accepted") refresh(false);
      return;
    }
    $("install-apple").hidden = !apple;
    $("install-other").hidden = apple;
    $<HTMLDialogElement>("install-help").showModal();
  });
}
$("install-dismiss").addEventListener("click", () => {
  localStorage.setItem(DISMISSED, "1");
  refresh();
});
refresh();
