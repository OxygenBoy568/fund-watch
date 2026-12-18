import { useState, useEffect } from "react";
export type Row = Record<string, any>;
export type Params = Record<
  string,
  string | number | undefined | null | boolean
>;
export function query(p: Params) {
  const q = new URLSearchParams();
  for (const [key, value] of Object.entries(p))
    if (value != null && value !== "") q.set(key, String(value));
  return q.toString();
}
export async function api(path: string, signal?: AbortSignal, body?: Row) {
  const res = await fetch("/api/" + path, {
    signal,
    ...(body
      ? {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(body),
        }
      : {}),
  });
  const data = await res.json();
  if (!res.ok) throw Error(data.error || "请求失败");
  return data;
}
export function useData(path: string | null, nonce = 0) {
  const [retry, setRetry] = useState(0);
  const key = JSON.stringify([path, retry, nonce]);
  const [result, set] = useState<{ key: string; data?: Row; error?: string }>({
    key: "",
  });
  useEffect(() => {
    if (!path) return;
    const ac = new AbortController();
    api(path, ac.signal)
      .then((data) => {
        if (!ac.signal.aborted) set({ key, data });
      })
      .catch((e) => {
        if (!ac.signal.aborted) set({ key, error: e.message });
      });
    return () => ac.abort();
  }, [key]);
  return {
    ...(result.key === key ? result : {}),
    retry: () => setRetry((x) => x + 1),
  };
}
export function useDelay<T>(x: T, ms = 250) {
  const [v, set] = useState(x);
  useEffect(() => {
    const id = setTimeout(() => set(x), ms);
    return () => clearTimeout(id);
  }, [x, ms]);
  return v;
}
export function read(key: string) {
  try {
    return localStorage.getItem(key);
  } catch {
    return null;
  }
}
export function write(key: string, x: string) {
  try {
    localStorage.setItem(key, x);
  } catch {}
}
export const validNumber = (v: any) =>
  v !== null && v !== undefined && v !== "" && Number.isFinite(Number(v));
export function fmt(v: any, n = 2, signed = false) {
  return validNumber(v)
    ? (signed && +v > 0 ? "+" : "") + Number(v).toFixed(n)
    : "—";
}
export const pct = (v: any) => (validNumber(v) ? fmt(v, 2, true) + "%" : "—");
export const tone = (v: any) => (+v > 0 ? "up" : +v < 0 ? "down" : "");
export const label = (period: string) =>
  period === "1y" ? "近一年" : "近半年";
export const formatTime = (s: string) =>
  s
    ? new Date(s).toLocaleString("zh-CN", {
        timeZone: "Asia/Shanghai",
        hour12: false,
      })
    : "—";
export const qs = () => new URLSearchParams(location.search);
export function navigate(p: Params, push = false) {
  history[push ? "pushState" : "replaceState"](
    history.state,
    "",
    location.pathname + "?" + query(p) + location.hash,
  );
}
export function openFund(c: string, period: string) {
  const url = "#" + query({ fund: c, period });
  if (location.hash.includes("fund="))
    history.replaceState(history.state, "", url);
  else history.pushState({ modal: true }, "", url);
  window.dispatchEvent(new Event("fund"));
}
