import { useEffect, useRef, useState, type ReactNode } from "react";
import {
  ChartNoAxesCombined,
  Star,
  Layers3,
  ChartSpline,
  Search,
  RefreshCw,
  X,
  ArrowUpRight,
  Database,
} from "lucide-react";
import {
  type Row,
  pct,
  tone,
  query,
  useData,
  useDelay,
  read,
  write,
  label,
  openFund,
} from "./api";
import { change, useWatch } from "./watchlist";
import { valid, type Weights, bound } from "./score";
const routes = [
  ["overview", "基金市场", ChartNoAxesCombined],
  ["watch", "我的关注", Star],
  ["forecast", "单月预测", ChartSpline],
  ["clusters", "走势归类", Layers3],
] as const;
export const page =
  location.pathname === "/"
    ? "overview"
    : location.pathname === "/index.html"
      ? "watch"
      : location.pathname.slice(1);
export function Nav({ children }: { children?: ReactNode }) {
  const store = useWatch();
  const side = ["overview", "watch"].includes(page);
  return (
    <header className={side ? "sidebar" : "topbar"}>
      <a className="brand" href="/overview">
        <img width="40" src="/favicon.svg" />
        <div>
          基金观察<small>FUND WATCH</small>
        </div>
      </a>
      <nav>
        {routes.map(([id, title, Icon]) => (
          <a
            key={id}
            href={"/" + id}
            aria-current={page === id ? "page" : undefined}
          >
            <Icon size={18} />
            {title}
            {id === "watch" && store.ready && (
              <b className="badge">{store.funds.length}</b>
            )}
          </a>
        ))}
      </nav>
      {children}
      {side && (
        <div className="sideFoot">
          <Database size={15} /> 天天基金公开数据
        </div>
      )}
    </header>
  );
}
export function Refresh({
  onClick,
  busy = false,
}: {
  onClick: () => void;
  busy?: boolean;
}) {
  return (
    <button onClick={onClick} disabled={busy}>
      <RefreshCw className={busy ? "spin" : ""} size={15} />
      刷新{page === "overview" ? "列表" : ""}
    </button>
  );
}
export function Fault({
  error,
  retry,
}: {
  error?: string;
  retry?: () => void;
}) {
  return error ? (
    <div className="error" role="alert">
      {error} {retry && <button onClick={retry}>重试</button>}
    </div>
  ) : null;
}
export function Loading({ text = "正在读取数据…" }: { text?: string }) {
  return (
    <div role="status" className="empty">
      <RefreshCw size={17} className="spin" /> {text}
    </div>
  );
}
export function Return({ v }: { v: any }) {
  return <span className={tone(v)}>{pct(v)}</span>;
}
export function Metric({
  title,
  children,
}: {
  title: string;
  children: ReactNode;
}) {
  return (
    <div className="metric">
      <small>{title}</small>
      <strong>{children}</strong>
    </div>
  );
}
export function Period({
  value,
  set,
}: {
  value: string;
  set: (x: string) => void;
}) {
  return (
    <div className="seg">
      {["6m", "1y"].map((p) => (
        <button key={p} aria-pressed={p === value} onClick={() => set(p)}>
          {label(p)}
        </button>
      ))}
    </div>
  );
}
export function PublicLink({ code }: { code: string }) {
  return (
    <a
      className="link"
      href={"https://fund.eastmoney.com/" + code + ".html"}
      target="_blank"
      rel="noreferrer"
    >
      天天基金资料 <ArrowUpRight size={15} />
    </a>
  );
}
export function FundLink({ fund, period }: { fund: Row; period: string }) {
  return (
    <a
      className="fundLink"
      href={"#" + query({ fund: fund.code, period })}
      onClick={(e) => {
        e.stopPropagation();
        if (!e.metaKey && !e.ctrlKey && !e.shiftKey && !e.altKey) {
          e.preventDefault();
          openFund(fund.code, period);
        }
      }}
    >
      {fund.name}
    </a>
  );
}
export function StarButton({
  fund,
  compact = false,
  remove = false,
}: {
  fund: Row;
  compact?: boolean;
  remove?: boolean;
}) {
  const s = useWatch(),
    [busy, set] = useState(false);
  const on = s.funds.some((f) => f.code === fund.code);
  const title = on ? "取消关注" : "加入关注";
  return (
    <button
      aria-label={title + " " + fund.code}
      title={title}
      className={"watchBtn " + (compact ? "icon " : "") + (on ? "saved" : "")}
      aria-pressed={on}
      disabled={busy || !s.ready}
      onClick={async (e) => {
        e.stopPropagation();
        set(true);
        try {
          await change({
            kind: on ? "remove" : "add",
            code: fund.code,
            name: fund.name,
          });
        } catch {
        } finally {
          set(false);
        }
      }}
    >
      {remove ? (
        <X size={15} />
      ) : (
        <Star size={17} fill={on ? "currentColor" : "none"} />
      )}{" "}
      {!compact && title}
    </button>
  );
}
export function Lookup({
  add = false,
  choose,
}: {
  add?: boolean;
  choose: (code: string) => void;
}) {
  const [v, set] = useState(""),
    [show, toggle] = useState(false),
    [i, highlight] = useState(0);
  const q = useDelay(v.trim(), add ? 300 : 250);
  const { data, error, retry } = useData(
    show && q.length >= 2 ? "search?" + query({ q }) : null,
  );
  const rows: Row[] = q === v.trim() ? data?.results || [] : [];
  function select(code?: string) {
    const c = code || (/^\d{6}$/.test(v.trim()) ? v.trim() : rows[i]?.code);
    if (c) {
      toggle(false);
      set("");
      choose(c);
    }
  }
  return (
    <div
      className="lookup"
      onBlur={(e) => {
        if (!e.currentTarget.contains(e.relatedTarget)) toggle(false);
      }}
    >
      <Search size={16} />
      <input
        aria-label={add ? "添加关注" : "定位基金"}
        placeholder={add ? "代码、名称或拼音" : "输入名称、代码或拼音定位基金"}
        maxLength={60}
        value={v}
        onChange={(e) => {
          set(e.target.value);
          toggle(true);
          highlight(0);
        }}
        onFocus={() => toggle(true)}
        onKeyDown={(e) => {
          if (e.key === "Escape") toggle(false);
          if (e.key === "Enter") select();
          if (["ArrowUp", "ArrowDown"].includes(e.key) && rows.length) {
            e.preventDefault();
            highlight(
              (i + (e.key === "ArrowDown" ? 1 : -1) + rows.length) %
                rows.length,
            );
          }
        }}
      />
      {add && (
        <button className="primary" onClick={() => select()}>
          添加
        </button>
      )}
      {show && q.length >= 2 && (
        <div className="suggest">
          {error ? (
            <Fault error={error} retry={retry} />
          ) : !data ? (
            <small>搜索中…</small>
          ) : !rows.length ? (
            <small>未找到匹配基金</small>
          ) : (
            rows.map((r, j) => (
              <button
                key={r.code}
                aria-pressed={i === j}
                onMouseDown={(e) => e.preventDefault()}
                onClick={() => select(r.code)}
              >
                {r.name}
                <small>
                  {r.code} · {r.type}
                </small>
              </button>
            ))
          )}
        </div>
      )}
    </div>
  );
}
export function Modal({
  close,
  children,
}: {
  close: () => void;
  children: ReactNode;
}) {
  const ref = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    const el = ref.current!,
      trigger = document.activeElement as HTMLElement,
      top = window.scrollY;
    const old = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    el.showModal();
    return () => {
      el.close();
      document.body.style.overflow = old;
      if (trigger?.isConnected) trigger.focus({ preventScroll: true });
      window.scrollTo({ top, behavior: "instant" });
    };
  }, []);
  return (
    <dialog
      ref={ref}
      onCancel={(e) => {
        e.preventDefault();
        close();
      }}
      onClick={(e) => {
        if (e.target === ref.current) close();
      }}
    >
      <div className="modal">
        <button className="close icon" aria-label="关闭" onClick={close}>
          <X size={19} />
        </button>
        {children}
      </div>
    </dialog>
  );
}
export const scoreKey = "fund-" + page + ".score-weights.v1";
export function getWeights() {
  try {
    const w = JSON.parse(read(scoreKey) || "null");
    if (valid(w)) return w as Weights;
  } catch {}
  return ["1", "1", "1"];
}
export function WeightsBox({
  weights,
  apply,
}: {
  weights: Weights;
  apply: (w: Weights) => void;
}) {
  const [draft, set] = useState(weights);
  return (
    <details className="weights">
      <summary>评分系数 · {weights.join(" / ")}</summary>
      <div className="row">
        {["近一月", "近半年", "近一年"].map((v, i) => (
          <label key={i}>
            {v} ×{" "}
            <input
              className="short"
              inputMode="decimal"
              value={draft[i]}
              onChange={(e) =>
                set(draft.map((x, j) => (i === j ? e.target.value : x)))
              }
            />
          </label>
        ))}
        <button onClick={() => set(["1", "1", "1"])}>全部设为 1</button>
        <button
          className="primary"
          disabled={!valid(draft)}
          onClick={() => {
            write(scoreKey, JSON.stringify(draft));
            apply(draft);
          }}
        >
          应用评分
        </button>
      </div>
      <small>
        {valid(draft)
          ? "得分 = 月涨幅 × " +
            draft[0] +
            " + 半年涨幅 × " +
            draft[1] +
            " + 年涨幅 × " +
            draft[2] +
            "。零系数忽略，参与项缺失显示数据不足。"
          : "请输入非负系数，至少一项大于零。"}
      </small>
    </details>
  );
}
export function rangeError(a: string, b: string) {
  try {
    const x = bound(a),
      y = bound(b);
    return x !== null && y !== null && x > y ? "最低值不能高于最高值" : "";
  } catch {
    return "请输入最多两位小数";
  }
}
export function Range({
  name,
  v,
  set,
}: {
  name: string;
  v: string[];
  set: (x: string[]) => void;
}) {
  return (
    <span className="row tight">
      {name}
      <input
        aria-label={"最低" + name}
        className="short"
        type="number"
        step=".01"
        placeholder="最低"
        value={v[0]}
        onChange={(e) => set([e.target.value, v[1]])}
      />
      至
      <input
        aria-label={"最高" + name}
        className="short"
        type="number"
        step=".01"
        placeholder="最高"
        value={v[1]}
        onChange={(e) => set([v[0], e.target.value])}
      />
    </span>
  );
}
export function Chips({
  options,
  values,
  set,
}: {
  options: Record<string, string>;
  values: string[];
  set: (v: string[]) => void;
}) {
  return (
    <div className="chips">
      {Object.entries({ "": "不限", ...options }).map(([k, name]) => (
        <button
          aria-pressed={k ? values.includes(k) : !values.length}
          key={k}
          onClick={() =>
            set(
              !k
                ? []
                : values.includes(k)
                  ? values.filter((x) => x !== k)
                  : [...values, k],
            )
          }
        >
          {name}
        </button>
      ))}
    </div>
  );
}
