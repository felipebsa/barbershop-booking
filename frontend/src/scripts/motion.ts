// Movimentos curtos que mostram o que mudou. Quem desligou animações no aparelho não vê nenhum.
const still = matchMedia("(prefers-reduced-motion: reduce)");

/** O conteúdo novo entra do lado para onde a pessoa foi: 1 é para a frente, -1 é para trás. */
export function slideIn(element: Element, direction: number) {
  if (still.matches) return;
  element.animate([{ opacity: 0, transform: `translateX(${Math.sign(direction) * 20}px)` }, { opacity: 1, transform: "none" }], {
    duration: 240,
    easing: "cubic-bezier(0.16, 1, 0.3, 1)",
  });
}

export function fadeIn(element: Element) {
  if (!still.matches) element.animate([{ opacity: 0 }, { opacity: 1 }], { duration: 180, easing: "ease-out" });
}

/** Um contorno que aparece e some no que acabou de mudar. */
export function highlight(element: Element) {
  if (still.matches) return;
  const ring = (color: string) => `0 0 0 3px ${color}`;
  element.animate(
    [{ boxShadow: ring("#c9252c") }, { boxShadow: ring("#c9252c"), offset: 0.5 }, { boxShadow: ring("transparent") }],
    { duration: 1600, easing: "ease-out" },
  );
}
