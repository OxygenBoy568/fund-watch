export type Weights = string[];
export const periods = ["1m", "6m", "1y"];
export const valid = (w: Weights) =>
  Array.isArray(w) &&
  w.length === 3 &&
  w.every(
    (x) =>
      typeof x === "string" &&
      /^(?:\d+\.?\d*|\.\d+)$/.test(x) &&
      x.length <= 24,
  ) &&
  w.some((x) => Number(x) > 0);
function decimal(x: string) {
  const [a, b = ""] = x.split(".");
  return { v: BigInt(a + b), n: b.length };
}
function cents(value: bigint, n: number) {
  const factor = 10n ** BigInt(n);
  const abs = value < 0n ? -value : value;
  return ((abs * 100n + factor / 2n) / factor) * (value < 0n ? -1n : 1n);
}
export function formatScore(c: bigint | null) {
  if (c == null) return "数据不足";
  const a = c < 0n ? -c : c;
  return (
    (c < 0n ? "-" : "") +
    String(a / 100n) +
    "." +
    String(a % 100n).padStart(2, "0")
  );
}
export function bound(s: string) {
  if (!s) return null;
  if (!/^[+-]?(?:\d+\.?\d{0,2}|\.\d{1,2})$/.test(s))
    throw Error("范围最多保留两位小数");
  const d = decimal(s);
  return cents(d.v, d.n);
}
export function inside(x: bigint | null, lo: string, hi: string) {
  const a = bound(lo),
    b = bound(hi);
  return (
    (a === null && b === null) ||
    (x !== null && (a === null || x >= a) && (b === null || x <= b))
  );
}
export function score(values: unknown[], w: Weights) {
  const terms = w.map((coef, i) => {
    const a = decimal(coef);
    if (a.v === 0n) return { v: 0n, n: 0 };
    const x = values[i];
    if (x == null || x === "" || !Number.isFinite(Number(x))) return null;
    const b = decimal(/e/i.test(String(x)) ? Number(x).toFixed(15) : String(x));
    return { v: a.v * b.v, n: a.n + b.n };
  });
  const n = Math.max(...terms.map((d) => d?.n ?? 0));
  const total = terms.some((d) => !d)
    ? null
    : cents(
        terms.reduce((v, d) => v + d!.v * 10n ** BigInt(n - d!.n), 0n),
        n,
      );
  return {
    total,
    parts: terms.map((d) => (d ? formatScore(cents(d.v, d.n)) : "—")),
  };
}
export function compare(a: bigint | null, b: bigint | null) {
  return a === b ? 0 : a === null ? 1 : b === null ? -1 : a > b ? -1 : 1;
}
