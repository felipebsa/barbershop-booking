// Claro ou escuro, antes de a página aparecer, para não piscar a cor errada.
// Sem escolha gravada, segue o aparelho.
(() => {
  const system = matchMedia("(prefers-color-scheme: dark)");
  const saved = () => {
    try {
      return localStorage.getItem("tema");
    } catch {
      return null;
    }
  };
  const apply = () => {
    const choice = saved();
    const dark = choice ? choice === "dark" : system.matches;
    document.documentElement.dataset.theme = dark ? "dark" : "light";
    dispatchEvent(new Event("tema"));
  };
  apply();
  system.addEventListener("change", apply);
  addEventListener("storage", apply); // mudou em outra aba
  window.setTheme = (choice) => {
    try {
      choice ? localStorage.setItem("tema", choice) : localStorage.removeItem("tema");
    } catch {}
    apply();
  };
})();
