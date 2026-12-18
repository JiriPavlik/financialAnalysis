export const fmtNumber = (v) =>
  typeof v === "number"
    ? Math.abs(v) >= 100
      ? v.toLocaleString(undefined, { maximumFractionDigits: 0 })
      : v.toLocaleString(undefined, { maximumFractionDigits: 2 })
    : v;

export const prettyKey = (k) =>
  k
    .replace(/_/g, " ")
    .replace(/\bpct\b/, "%")
    .replace(/^\w/, (c) => c.toUpperCase());

export const pct = (a, b) => (b ? Math.round((1000 * a) / b) / 10 : null);
