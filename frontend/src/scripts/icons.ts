export function icon(name: string) {
  const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  const use = document.createElementNS("http://www.w3.org/2000/svg", "use");
  svg.setAttribute("class", "icon");
  svg.setAttribute("aria-hidden", "true");
  use.setAttribute("href", `#i-${name}`);
  svg.append(use);
  return svg;
}

/** Troca o conteúdo de um botão por símbolo e texto. */
export const setLabel = (element: HTMLElement, name: string, text: string) =>
  element.replaceChildren(icon(name), text);
