// Dados da barbearia. O que ficar vazio não aparece no site.
// Serviços, preços e horários são editados pelo dono em /painel, não aqui.
export interface Barbearia {
  nome: string;
  logo: string;
  cidade: string;
  descricao: string;
  whatsapp: string;
  instagram: string;
  endereco: string;
  mapa: string;
  regras: { horasParaCancelar: number; toleranciaMinutos: number };
  fotos: { arquivo: string; descricao: string }[];
  linkPainel?: string;
}

// Marca de demonstração. Troque pelos dados reais só na instalação de um cliente.
export const barbearia: Barbearia = {
  nome: "Quinta Navalha",
  logo: "/logo-vitrine.svg",
  cidade: "Jundiaí, SP",
  // Aparece no Google e quando o link é compartilhado.
  descricao: "Escolha o horário, pague no Pix e chegue na hora.",

  whatsapp: "5511930683838", // só números, com 55 e DDD. Na demonstração é o do Felipe.
  instagram: "", // só o usuário, sem @
  endereco: "Rua das Navalhas, 5", // rua, número e bairro
  mapa: "", // link do Google Maps

  // Prazos das regras de atraso e desistência. Os textos do site usam estes números.
  regras: { horasParaCancelar: 6, toleranciaMinutos: 10 },

  // Coloque os arquivos em public/fotos e liste aqui: { arquivo: "corte.webp", descricao: "..." }
  fotos: [],
  linkPainel: "/painel/",
};
