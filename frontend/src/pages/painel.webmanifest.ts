import { barbearia } from "../barbearia";

// Permite instalar o painel na tela de início. No iPhone, os avisos só chegam assim.
export const GET = () =>
  new Response(
    JSON.stringify({
      name: `Painel, ${barbearia.nome}`,
      short_name: "Agenda",
      lang: "pt-BR",
      start_url: "/painel/",
      scope: "/",
      display: "standalone",
      background_color: "#e4e7e6",
      theme_color: "#0c0e12",
      icons: [
        { src: "/icone-192.png", sizes: "192x192", type: "image/png" },
        { src: "/icone-512.png", sizes: "512x512", type: "image/png" },
      ],
    }),
  );
