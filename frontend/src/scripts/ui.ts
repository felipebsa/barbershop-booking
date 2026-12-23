// Peças que todas as telas do painel usam.
import { ApiError, clearToken } from "./api";
import { icon, setLabel } from "./icons";
import { fadeIn } from "./motion";

export const $ = <T extends HTMLElement>(id: string) => document.getElementById(id) as T;

/** Cria um elemento. O texto entra como texto, nunca como HTML: há nome de cliente no meio. */
export function el<K extends keyof HTMLElementTagNameMap>(tag: K, className = "", ...children: (Node | string)[]) {
  const element = document.createElement(tag);
  element.className = className;
  element.append(...children);
  return element;
}

export function button(className: string, label: string, symbol: string, action: () => void) {
  const element = el("button", className, icon(symbol), label);
  element.type = "button";
  element.addEventListener("click", action);
  return element;
}

let timer = 0;
let undoAction: (() => void) | undefined;

/** Recado curto. Com `undo`, mostra o botão de desfazer e fica mais tempo na tela. */
export function say(message: string, options: { failed?: boolean; undo?: () => void } = {}) {
  const notice = $("notice");
  if (notice.matches(":popover-open")) notice.hidePopover();
  $("notice-text").textContent = message;
  notice.classList.toggle("failed", !!options.failed);
  undoAction = options.undo;
  $("notice-undo").hidden = !undoAction;
  notice.showPopover(); // fica por cima até de uma janela aberta
  clearTimeout(timer);
  timer = window.setTimeout(hideNotice, undoAction ? 10_000 : 6000);
}
export function hideNotice() {
  const notice = $("notice");
  if (notice.matches(":popover-open")) notice.hidePopover();
}
$("notice-undo").addEventListener("click", () => {
  hideNotice();
  undoAction?.();
});

export function show(logged: boolean) {
  $("login").hidden = logged;
  $("panel").hidden = !logged;
}

export function fail(error: unknown) {
  if (error instanceof ApiError && error.status === 401) {
    clearToken();
    document.querySelectorAll("dialog[open]").forEach((dialog) => (dialog as HTMLDialogElement).close());
    show(false);
  } else say((error as Error).message, { failed: true });
}

export function openTab(name: string) {
  for (const tab of document.querySelectorAll<HTMLElement>("[data-tab]")) {
    tab.setAttribute("aria-pressed", String(tab.dataset.tab === name));
    const page = $(`tab-${tab.dataset.tab}`);
    const opening = page.hidden && tab.dataset.tab === name;
    page.hidden = tab.dataset.tab !== name;
    if (opening) fadeIn(page);
  }
  scrollTo(0, 0);
}

for (const dismiss of document.querySelectorAll("[data-dismiss]")) {
  dismiss.addEventListener("click", () => dismiss.closest("dialog")!.close());
}
// Tocar fora da janela também fecha.
for (const dialog of document.querySelectorAll("dialog")) {
  dialog.addEventListener("click", (event) => {
    if (event.target !== dialog) return;
    const box = dialog.getBoundingClientRect();
    const inside = event.clientX >= box.left && event.clientX <= box.right && event.clientY >= box.top && event.clientY <= box.bottom;
    if (!inside && event.detail) dialog.close();
  });
}

/** Salva mostrando o andamento no próprio botão: Salvando, depois Salvo. */
export async function saveWith(button: HTMLButtonElement, label: string, action: () => Promise<void>) {
  let saved = false;
  button.disabled = true;
  setLabel(button, "timer", "Salvando");
  try {
    await action();
    saved = true;
    button.classList.add("done");
    setLabel(button, "circle-check", "Salvo");
    await new Promise((resolve) => setTimeout(resolve, 1500));
  } catch (error) {
    fail(error);
  }
  button.classList.remove("done");
  setLabel(button, "check", label);
  button.disabled = false;
  return saved;
}

/** Ações que não têm volta pedem um segundo toque. */
export function onSecondTap(element: HTMLElement, action: () => void) {
  element.addEventListener("click", () => {
    if (element.dataset.sure) return action();
    element.dataset.sure = "1";
    element.textContent = "Toque de novo para confirmar";
  });
}
