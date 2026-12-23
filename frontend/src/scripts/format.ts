// A API devolve as datas já no fuso da barbearia ("2026-12-29T09:00:00-03:00"). O texto é lido
// direto daí, para um celular em outro fuso não mostrar a hora errada.
export const dayOf = (iso: string) => iso.slice(0, 10);
export const timeOf = (iso: string) => iso.slice(11, 16);

export const money = (cents: number) =>
  (cents / 100).toLocaleString("pt-BR", { style: "currency", currency: "BRL" });

const utc = (day: string) => new Date(`${day}T12:00:00Z`);
const format = (day: string, options: Intl.DateTimeFormatOptions) =>
  utc(day).toLocaleDateString("pt-BR", { ...options, timeZone: "UTC" });

export const addDays = (day: string, amount: number) => {
  const date = utc(day);
  date.setUTCDate(date.getUTCDate() + amount);
  return date.toISOString().slice(0, 10);
};
export const weekDays = (monday: string) => Array.from({ length: 7 }, (_, i) => addDays(monday, i));

export const weekdayShort = (day: string) => format(day, { weekday: "short" }).replace(".", "");
export const dayNumber = (day: string) => String(Number(day.slice(8)));
export const longDay = (day: string) => format(day, { weekday: "long", day: "numeric", month: "long" });
export const capital = (text: string) => text[0].toUpperCase() + text.slice(1);
/** Título: "Quinta, 7 de janeiro". */
export const dayTitle = (day: string) => capital(longDay(day).replace("-feira", ""));
export const shortDate = (day: string) => `${dayNumber(day)}/${day.slice(5, 7)}`;
export const relativeDay = (day: string, today: string) =>
  day === today ? "hoje" : day === addDays(today, 1) ? "amanhã" : longDay(day);

export function weekLabel(monday: string) {
  const sunday = addDays(monday, 6);
  const month = (day: string) => format(day, { month: "long" });
  return month(monday) === month(sunday)
    ? `${dayNumber(monday)} a ${dayNumber(sunday)} de ${month(sunday)}`
    : `${dayNumber(monday)} de ${month(monday)} a ${dayNumber(sunday)} de ${month(sunday)}`;
}

/** 5511912345678 vira (11) 91234-5678. */
export const phoneLabel = (phone: string) => phone.replace(/^55(\d{2})(\d{4,5})(\d{4})$/, "($1) $2-$3");
/** Arruma o que a pessoa digitou. Se não parecer um telefone, deixa como está para ela corrigir. */
export const tidyPhone = (text: string) => {
  const digits = text.replace(/\D/g, "").replace(/^0+/, "").replace(/^55(?=\d{10,11}$)/, "");
  return /^\d{10,11}$/.test(digits) ? phoneLabel(`55${digits}`) : text;
};

export const clock = (seconds: number) =>
  `${Math.floor(seconds / 60)}:${String(seconds % 60).padStart(2, "0")}`;
export const minutes = (total: number) => {
  const hours = Math.floor(total / 60);
  const rest = total % 60;
  if (!hours) return `${rest} min`;
  return rest ? `${hours} h ${rest} min` : `${hours} h`;
};
