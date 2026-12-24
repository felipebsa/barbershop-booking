import { loadAlerts, turnOff } from "./alerts";
import { api, ApiError, clearToken, saveToken } from "./api";
import "./clients";
import { loadHours } from "./hours";
import "./install";
import { loadReminders } from "./reminders";
import { themeOptions } from "./theme";
import { loadDone, loadServices, services } from "./services";
import { $, fail, hideNotice, openTab, say, show } from "./ui";
import { load, week } from "./week";

const loginError = $("login-error");

async function loadAccount() {
  const { username } = await api<{ username: string }>("/auth/me");
  for (const place of document.querySelectorAll("[data-username]")) place.textContent = username;
}

async function start() {
  try {
    await load(); // sozinha: sem login, para por aqui
    await Promise.all([loadServices(), loadHours(), loadReminders(), loadAlerts(), loadAccount()]);
    show(true);
    if (!services.length) {
      openTab("services");
      say("Cadastre os serviços para o site começar a receber reservas.");
    }
  } catch (error) {
    show(false);
    if (!(error instanceof ApiError && error.status === 401)) {
      loginError.textContent = (error as Error).message;
      loginError.hidden = false;
    }
  }
}

$<HTMLFormElement>("login-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  const form = event.currentTarget as HTMLFormElement;
  loginError.hidden = true;
  try {
    const fields = new FormData(form);
    const credentials = new URLSearchParams({
      username: String(fields.get("username")),
      password: String(fields.get("password")),
    });
    const { access_token } = await api<{ access_token: string }>("/auth/login", "POST", credentials);
    saveToken(access_token);
    form.reset();
    await start();
    if (services.length) say(`Você entrou como ${credentials.get("username")!.trim()}.`);
  } catch (error) {
    loginError.textContent = (error as Error).message;
    loginError.hidden = false;
  }
});
$("logout").addEventListener("click", () => $<HTMLDialogElement>("logout-sheet").showModal());
$("logout-sure").addEventListener("click", async () => {
  $<HTMLDialogElement>("logout-sheet").close();
  await turnOff().catch(() => {});
  clearToken();
  openTab("agenda");
  show(false);
});

for (const tab of document.querySelectorAll<HTMLElement>("[data-tab]")) {
  tab.addEventListener("click", () => {
    hideNotice(); // não pode cobrir o botão de salvar
    openTab(tab.dataset.tab!);
    if (tab.dataset.tab === "services") loadDone().catch(fail);
  });
}

themeOptions($("theme"));

// Reserva nova aparece sozinha, menos com uma janela aberta, para não mexer no que a pessoa está lendo.
const refresh = () => {
  if (document.hidden || $("panel").hidden || document.querySelector("dialog[open]")) return;
  // Sem internet, tenta de novo na próxima. Se o login venceu, avisa: a agenda na tela estaria parada.
  load(week.week).catch((error) => error.status === 401 && fail(error));
  loadReminders().catch(() => {});
};
setInterval(refresh, 15_000);
document.addEventListener("visibilitychange", refresh);
start();
