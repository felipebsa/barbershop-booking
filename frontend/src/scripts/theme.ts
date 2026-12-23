// A escolha de claro ou escuro. Quem aplica a cor é public/tema.js, que roda antes da página.
declare global {
  interface Window {
    setTheme(choice: string): void;
  }
}

const isDark = () => document.documentElement.dataset.theme === "dark";

/** Botão do site: troca direto entre claro e escuro. */
export function themeButton(button: HTMLElement) {
  const refresh = () => button.setAttribute("aria-label", isDark() ? "Usar modo claro" : "Usar modo escuro");
  button.addEventListener("click", () => window.setTheme(isDark() ? "light" : "dark"));
  addEventListener("tema", refresh);
  refresh();
}

/** As três opções dos Ajustes do painel. A vazia segue o aparelho. */
export function themeOptions(form: HTMLElement) {
  const refresh = () => {
    let saved = "";
    try {
      saved = localStorage.getItem("tema") ?? "";
    } catch {}
    form.querySelector<HTMLInputElement>(`[value="${saved}"]`)!.checked = true;
  };
  form.addEventListener("change", (event) => window.setTheme((event.target as HTMLInputElement).value));
  addEventListener("tema", refresh);
  refresh();
}
