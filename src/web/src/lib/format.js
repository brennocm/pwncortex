const dtf = new Intl.DateTimeFormat("pt-BR", { day: "2-digit", month: "2-digit", year: "numeric" });
const dttf = new Intl.DateTimeFormat("pt-BR", { day: "2-digit", month: "2-digit", hour: "2-digit", minute: "2-digit" });
const tf = new Intl.DateTimeFormat("pt-BR", { hour: "2-digit", minute: "2-digit" });

/* API datetimes are naive UTC. */
const parse = (v) => (v ? new Date(/[zZ]|[+-]\d\d:\d\d$/.test(v) || v.length <= 10 ? v : `${v}Z`) : null);

export const fmtDate = (v) => (v ? dtf.format(v.length <= 10 ? new Date(`${v}T12:00:00`) : parse(v)) : "");
export const fmtDateTime = (v) => (v ? dttf.format(parse(v)) : "");
export const fmtTime = (d) => tf.format(d);

export function fmtSize(n) {
  if (n == null) return "";
  if (n < 1024) return `${n} B`;
  if (n < 1024 * 1024) return `${(n / 1024).toFixed(0)} KB`;
  return `${(n / 1024 / 1024).toFixed(1)} MB`;
}

export function plural(n, one, many) {
  return `${n.toLocaleString("pt-BR")} ${n === 1 ? one : many}`;
}
