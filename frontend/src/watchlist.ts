import { useSyncExternalStore } from "react";
export type Fund = { code: string; name: string; order: number };
type Store = { funds: Fund[]; period: string; selected: string; next: number };
type Operation = {
  kind: "add" | "remove" | "select" | "rename" | "period";
  code: string;
  name?: string;
};
const legacy = "fund-watch.v1",
  fallback = "fund-watch.compat",
  revision = "fund-watch.revision";
const initial = { code: "023313", name: "国泰聚鑫量化选股混合发起A" };
export function migrate(raw: string | null): Store {
  const old = raw === null ? { funds: [initial] } : JSON.parse(raw);
  if (!Array.isArray(old?.funds)) throw Error("旧关注记录损坏，原值已保留");
  const seen = new Set(),
    funds: Fund[] = [];
  for (const f of old.funds) {
    if (
      typeof f?.code !== "string" ||
      !/^\d{6}$/.test(f.code) ||
      seen.has(f.code)
    )
      continue;
    seen.add(f.code);
    funds.push({
      code: f.code,
      name: String(f.name || f.code).slice(0, 120),
      order: funds.length,
    });
  }
  return {
    funds,
    selected: seen.has(old.selected) ? old.selected : funds[0]?.code || "",
    period: old.period === "6m" ? "6m" : "1y",
    next: funds.length,
  };
}
function apply(s: Store, op: Operation) {
  const { code, kind, name } = op;
  const f = s.funds.find((x) => x.code === code);
  if (kind === "period") s.period = code;
  if (kind === "add" && !f)
    s.funds.push({ code, name: (name || code).slice(0, 120), order: s.next++ });
  if (kind === "remove") s.funds = s.funds.filter((x) => x.code !== code);
  if (kind === "rename" && f && name) f.name = name.slice(0, 120);
  if (kind === "select" || kind === "add") s.selected = code;
  if (!s.funds.some((x) => x.code === s.selected))
    s.selected = s.funds[0]?.code || "";
}
let state: Store & { ready: boolean; error?: string } = {
  funds: [],
  selected: "",
  period: "1y",
  next: 0,
  ready: false,
};
let db: IDBDatabase | undefined, channel: BroadcastChannel | undefined;
const listeners = new Set<() => void>();
function publish(v: typeof state) {
  state = v;
  listeners.forEach((fn) => fn());
}
export function useWatch() {
  return useSyncExternalStore(
    (fn) => {
      listeners.add(fn);
      return () => {
        listeners.delete(fn);
      };
    },
    () => state,
  );
}
function request<T>(r: IDBRequest<T>) {
  return new Promise<T>((resolve, reject) => {
    r.onsuccess = () => resolve(r.result);
    r.onerror = () => reject(r.error);
  });
}
async function transaction(ops: Operation[], init = false) {
  if (!("indexedDB" in window) || !window.indexedDB) {
    const mutate = () => {
      const raw = localStorage.getItem(fallback);
      const s: Store = raw
        ? JSON.parse(raw)
        : migrate(localStorage.getItem(legacy));
      ops.forEach((op) => apply(s, op));
      if (!raw || ops.length) localStorage.setItem(fallback, JSON.stringify(s));
      return s;
    };
    return navigator.locks
      ? navigator.locks.request(fallback, mutate)
      : mutate();
  }
  if (!db) {
    const r = indexedDB.open("fund-watch", 1);
    r.onupgradeneeded = () => {
      r.result.createObjectStore("funds", { keyPath: "code" });
      r.result.createObjectStore("meta");
    };
    db = await request(r);
  }
  const tx = db.transaction(
    ["funds", "meta"],
    ops.length || init ? "readwrite" : "readonly",
  );
  const done = new Promise<void>((ok, bad) => {
    tx.oncomplete = () => ok();
    tx.onabort = () => bad(tx.error);
  });
  const items = tx.objectStore("funds"),
    meta = tx.objectStore("meta");
  const [rows, pref, next, migrated] = await Promise.all([
    request(items.getAll()),
    request(meta.get("preferences")),
    request(meta.get("next-order")),
    request(meta.get("migrated-v1")),
  ]);
  let s: Store = {
    funds: rows.sort((a, b) => a.order - b.order),
    period: pref?.period || "1y",
    selected: pref?.selected || "",
    next: next ?? 0,
  };
  if (!migrated && init) {
    s = migrate(localStorage.getItem(legacy));
    s.funds.forEach((x) => items.put(x));
    meta.put(true, "migrated-v1");
  }
  for (const op of ops) {
    const was = s.funds.find((x) => x.code === op.code);
    const prev = was?.name;
    apply(s, op);
    if (op.kind === "remove") items.delete(op.code);
    if (op.kind === "add" && !was) items.add(s.funds.at(-1)!);
    if (op.kind === "rename" && was && was.name !== prev) items.put(was);
  }
  if (!s.funds.some((x) => x.code === s.selected))
    s.selected = s.funds[0]?.code || "";
  if (ops.length || init) {
    meta.put({ selected: s.selected, period: s.period }, "preferences");
    meta.put(s.next, "next-order");
  }
  await done;
  return s;
}
let pending = Promise.resolve();
function sync(ops: Operation[] = [], init = false) {
  const task = pending.then(async () => {
    let s = await transaction(ops, init);
    if (ops.length) s = await transaction([]);
    publish({ ...s, ready: true });
    if (ops.length) {
      channel?.postMessage(1);
      try {
        localStorage.setItem(revision, Date.now() + ":" + Math.random());
      } catch {}
    }
  });
  pending = task.catch(() =>
    publish({
      ...state,
      error: "关注存储读写失败，请检查浏览器权限、配额或旧记录。原名单已保留。",
    }),
  );
  return task;
}
export function change(op: Operation | Operation[]) {
  return sync(Array.isArray(op) ? op : [op]);
}
export function startWatch() {
  try {
    channel = new BroadcastChannel("fund-watch.v2");
    channel.onmessage = () => void sync().catch(() => {});
  } catch {}
  window.addEventListener("storage", (e) => {
    if (e.key === revision) void sync().catch(() => {});
  });
  void sync([], true).catch(() => {});
}
