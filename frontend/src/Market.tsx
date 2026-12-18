import { useEffect, useLayoutEffect, useRef, useState } from "react";
import {
  ArrowDown,
  ArrowUp,
  SlidersHorizontal,
  Search,
  X,
  ChartLine,
} from "lucide-react";
import {
  type Row,
  api,
  query,
  qs,
  fmt,
  pct,
  label,
  openFund,
  useData,
  navigate,
  read,
  write,
  formatTime,
} from "./api";
import {
  Chips,
  Fault,
  FundLink,
  Lookup,
  Metric,
  Nav,
  Period,
  Range,
  Refresh,
  Return,
  StarButton,
  rangeError,
} from "./ui";
import { Chart } from "./Chart";
const views = { rank: "市场排行", money: "货币收益榜", catalog: "完整目录" };
const types = {
  gp: "股票",
  hh: "混合",
  zq: "债券",
  zs: "指数",
  qdii: "QDII",
  fof: "FOF",
};
const more = [
  "scale",
  "age",
  "rating",
  "theme",
  "min_return",
  "max_return",
  "as_of",
];
const options: Record<string, string> = {
  company: "companies",
  scale: "scales",
  age: "ages",
  rating: "ratings",
  theme: "themes",
};
const names: Record<string, string> = {
  company: "基金公司",
  scale: "基金规模",
  age: "成立年限",
  rating: "机构评级",
  theme: "投资主题",
  min_return: "最低涨幅",
  max_return: "最高涨幅",
  as_of: "截止日",
  q: "搜索",
  type: "目录类型",
};
function sorts(view: string): Record<string, string> {
  return view === "money"
    ? {
        return: "区间收益",
        "1m": "近一月收益",
        annualized_7d: "七日年化",
        income: "万份收益",
      }
    : {
        return: "区间涨幅",
        "1d": "日涨跌",
        "1w": "近一周涨幅",
        "1m": "近一月涨幅",
        "3m": "近一季涨幅",
        ytd: "今年以来",
        inception: "成立以来",
        min_purchase: "购买起点",
      };
}
function canonical(p: Row) {
  const params = new URLSearchParams(query(p));
  params.sort();
  return params.toString();
}
function initial(): Row {
  const q = qs(),
    view = q.get("view") || (q.has("q") || q.has("type") ? "catalog" : "rank");
  let pref: Row = {};
  try {
    pref = JSON.parse(read("fund-list-sort.v1") || "{}");
  } catch {}
  const sort = q.get("sort") || pref?.[view]?.sort || "return";
  const result: Row = {
    view: Object.hasOwn(views, view) ? view : "rank",
    page: Math.max(1, parseInt(q.get("page") || "1") || 1),
    size: q.get("size") === "24" ? 24 : 12,
    period:
      (q.get("period") || read("fund-overview-period")) === "6m" ? "6m" : "1y",
    sort: Object.hasOwn(sorts(view), sort) ? sort : "return",
    order: (q.get("order") || pref?.[view]?.order) === "asc" ? "asc" : "desc",
  };
  for (const k of view === "catalog"
    ? ["q", "type"]
    : view === "rank"
      ? ["types", "company", ...more]
      : [])
    if (q.get(k)) result[k] = q.get(k);
  return result;
}
const snapshots = new Map<string, { data: Row; time: number }>();
let inFlight = 0;
const waiting: (() => void)[] = [];
async function historyFor(key: string, signal: AbortSignal, force: boolean) {
  const hit = snapshots.get(key);
  if (!force && hit && hit.time > Date.now()) return hit.data;
  if (inFlight >= 4) await new Promise<void>((ok) => waiting.push(ok));
  inFlight++;
  try {
    signal.throwIfAborted();
    const data = await api(key + (force ? "&refresh=1" : ""), signal);
    snapshots.set(key, {
      data,
      time: Date.now() + (data.series ? 300000 : 30000),
    });
    if (snapshots.size > 96) snapshots.delete(snapshots.keys().next().value!);
    return data;
  } finally {
    inFlight--;
    waiting.shift()?.();
  }
}
function Card({
  r,
  p,
  data,
  retry,
}: {
  r: Row;
  p: Row;
  data?: Row;
  retry: () => void;
}) {
  const s = data?.series,
    money =
      r.kind === "money" || data?.return_basis === "money_income_estimate";
  const catalog = p.view === "catalog";
  const main = catalog ? s?.end_return_pct : r.period_return_pct;
  const extra =
    !catalog &&
    !["return", "1m", "1d", "annualized_7d", "income"].includes(p.sort);
  const mismatch =
    s && r.nav_date && !p.as_of && r.nav_date !== s.latest_nav_date;
  return (
    <article
      className="fundCard"
      data-code={r.code}
      onClick={(e) => {
        e.currentTarget
          .querySelector<HTMLAnchorElement>("a")
          ?.focus({ preventScroll: true });
        openFund(r.code, p.period);
      }}
    >
      <div className="between top">
        <div>
          <FundLink fund={r} period={p.period} />
          <div className="sub">
            {r.rank && <b className="rank">#{r.rank}</b>}
            <span>{r.code}</span>
            <span>{r.type}</span>
          </div>
        </div>
        <StarButton compact fund={r} />
      </div>
      <div className="cardValues">
        <Metric
          title={label(p.period) + (catalog ? "累计" : money ? "收益" : "涨幅")}
        >
          <Return v={main} />
        </Metric>
        {catalog ? (
          <Metric title="计算口径">
            {money ? "万份收益估算" : "复权累计"}
          </Metric>
        ) : (
          <>
            <Metric title={money ? "七日年化" : "日涨跌"}>
              <Return v={money ? r.annualized_7d_pct : r.return_1d_pct} />
            </Metric>
            <Metric title={money ? "万份收益" : "近一月"}>
              {money ? (
                fmt(r.income_per_10k, 4)
              ) : (
                <Return v={r.return_1m_pct} />
              )}
            </Metric>
          </>
        )}
      </div>
      {extra && (
        <small>
          {sorts(p.view)[p.sort]}　
          {p.sort === "min_purchase"
            ? fmt(r.min_purchase) + " 元"
            : pct(r["return_" + p.sort + "_pct"])}
        </small>
      )}
      {money && p.sort === "1m" && (
        <small>近一月收益　{pct(r.return_1m_pct)}</small>
      )}
      {s ? (
        <>
          <Chart mode="card" history={s.points} />
          <div className="between dates">
            <span>{s.actual_start_date}</span>
            <span>
              {!s.complete_window && "历史不足 · "}
              {s.latest_nav_date}
            </span>
          </div>
          <div className="draw">
            <ChartLine size={15} />
            {money ? "估算" : ""}最大回撤 <b>{s.max_drawdown_pct}%</b>
            <small>
              {s.max_drawdown_start_date &&
                s.max_drawdown_start_date + " → " + s.max_drawdown_end_date}
            </small>
          </div>
        </>
      ) : data ? (
        <div className="chartError" onClick={(e) => e.stopPropagation()}>
          <details>
            <summary>曲线暂不可用</summary>
            {data.error}
          </details>
          <button onClick={retry}>重试</button>
        </div>
      ) : (
        <div className="skeleton plot" />
      )}
      {!catalog && (
        <div className="between footer">
          <span>
            {money ? "万份收益复利估算" : "单位净值　" + fmt(r.unit_nav, 4)}
          </span>
          <span>
            {mismatch ? "披露日不同 · " : ""}
            {r.nav_date || "—"}
          </span>
        </div>
      )}
    </article>
  );
}
type Page = { page: number; items: Row[] };
export function Market() {
  const [p, set] = useState(initial),
    [nonce, bump] = useState(0),
    [pages, put] = useState<Page[]>([]),
    [meta, info] = useState<Row>(),
    [plots, plot] = useState<Record<string, Row>>({}),
    [busy, loading] = useState(false),
    [errors, fail] = useState<Record<string, string>>({});
  const [advanced, expand] = useState(false),
    [draft, edit] = useState<Row>(p),
    [keyword, search] = useState(p.q || ""),
    [jump, to] = useState(String(p.page)),
    [invalid, warn] = useState("");
  const catalog = useData("catalog?page_size=1"),
    opts = useData(p.view === "rank" ? "list/options" : null);
  const root = useRef<HTMLDivElement>(null),
    bar = useRef<HTMLDivElement>(null),
    field = useRef<HTMLInputElement>(null);
  const intent = useRef(0),
    anchor = useRef<{ el: HTMLElement; y: number } | null>(null),
    current = useRef(p.page),
    active = useRef<AbortController | null>(null),
    lock = useRef(false);
  const [columns, resize] = useState(3);
  const isCat = p.view === "catalog",
    isRank = p.view === "rank";
  const all = pages.flatMap((pg) => pg.items),
    ready = all.filter((x) => plots[x.code]),
    bad = ready.filter((x) => !plots[x.code]?.series).length;
  const total = meta?.total_pages || 0,
    first = pages[0]?.page || 0,
    last = pages.at(-1)?.page || 0;
  function update(values: Row, push = false, reset = false) {
    if (reset) {
      try {
        const saved = JSON.parse(read("fund-list-sort.v1") || "{}")?.[
          values.view
        ];
        if (saved && Object.hasOwn(sorts(values.view), saved.sort))
          Object.assign(values, {
            sort: saved.sort,
            order: saved.order === "asc" ? "asc" : "desc",
          });
      } catch {}
    }
    const next: Row = {
      ...(reset
        ? { period: p.period, size: p.size, sort: "return", order: "desc" }
        : p),
      page: 1,
      ...values,
    };
    if (!next.min_return && !next.max_return) delete next.as_of;
    current.current = next.page;
    to(String(next.page));
    set(next);
    edit(next);
    warn("");
    navigate(next, push);
    intent.current = 0;
    write("fund-overview-period", next.period);
    let prefs: Row = {};
    try {
      prefs = JSON.parse(read("fund-list-sort.v1") || "{}") || {};
    } catch {}
    write(
      "fund-list-sort.v1",
      JSON.stringify({
        ...prefs,
        [next.view]: { sort: next.sort, order: next.order },
      }),
    );
    window.scrollTo(0, 0);
  }
  useEffect(() => {
    const pop = () => {
      if (location.hash) return;
      const next = initial();
      if (canonical(next) !== canonical({ ...p, page: current.current })) {
        current.current = next.page;
        set(next);
        edit(next);
        to(String(next.page));
        search(next.q || "");
      }
    };
    const width = () =>
      resize(
        innerWidth <= 650
          ? 1
          : innerWidth <= 1250
            ? 2
            : innerWidth <= 1699
              ? 3
              : 4,
      );
    width();
    window.addEventListener("resize", width);
    window.addEventListener("popstate", pop);
    return () => {
      window.removeEventListener("resize", width);
      window.removeEventListener("popstate", pop);
    };
  }, [p]);
  function fetchPlot(c: string, signal: AbortSignal, force = false) {
    const key =
      "overview/" + c + "?" + query({ period: p.period, as_of: p.as_of });
    historyFor(key, signal, force)
      .catch((e) => ({ error: e.message }))
      .then((data) => {
        if (!signal.aborted) plot((prev) => ({ ...prev, [c]: data }));
      });
  }
  async function load(
    page: number,
    side: string,
    signal: AbortSignal,
    refresh = false,
  ) {
    if (lock.current) return;
    lock.current = true;
    loading(true);
    fail((old) => ({ ...old, [side]: "" }));
    const { size, view, sort, period, order, ...rest } = p;
    try {
      const path =
        (isCat ? "catalog" : "list") +
        "?" +
        query({
          ...rest,
          page,
          page_size: size,
          ...(isCat ? {} : { view, sort, period, order }),
          refresh: refresh ? 1 : undefined,
        });
      const data = await api(path, signal);
      if (signal.aborted) return;
      if (side !== "main" && data.page !== page)
        throw Error("榜单页码变化，请刷新列表");
      const existing = new Set(side === "main" ? [] : all.map((x) => x.code));
      const items = data.items.filter((r: Row) => !existing.has(r.code));
      const pg = { page: data.page, items };
      if (side === "prev") remember();
      put((prev) =>
        side === "main"
          ? [pg]
          : side === "prev"
            ? [pg, ...prev]
            : [...prev, pg],
      );
      info(data);
      if (side === "main") {
        current.current = data.page;
        to(String(data.page));
        if (!location.hash && !qs().has("fund"))
          navigate({ ...p, page: data.page });
      }
      items.forEach((r: Row) => fetchPlot(r.code, signal, refresh));
    } catch (e) {
      if (!signal.aborted)
        fail((old) => ({ ...old, [side]: (e as Error).message }));
    } finally {
      if (!signal.aborted) {
        loading(false);
        lock.current = false;
      }
    }
  }
  const refreshed = useRef(false);
  useLayoutEffect(() => {
    const ac = new AbortController();
    active.current = ac;
    lock.current = false;
    anchor.current = null;
    put([]);
    plot({});
    info(undefined);
    fail({});
    void load(p.page, "main", ac.signal, refreshed.current);
    refreshed.current = false;
    return () => ac.abort();
  }, [p, nonce]);
  function remember() {
    const line = bar.current?.getBoundingClientRect().bottom || 0;
    const el = Array.from(
      root.current?.querySelectorAll<HTMLElement>("article") || [],
    ).find((x) => x.getBoundingClientRect().bottom > line);
    anchor.current = el ? { el, y: el.getBoundingClientRect().top } : null;
  }
  function adjust() {
    const a = anchor.current;
    if (a?.el.isConnected) {
      const delta = a.el.getBoundingClientRect().top - a.y;
      if (Math.abs(delta) > 0.5) window.scrollBy(0, delta);
    }
  }
  useLayoutEffect(adjust, [pages, plots]);
  function adjacent(side: "prev" | "next") {
    if (busy || ready.length < all.length || !pages.length) return;
    const n = side === "prev" ? first - 1 : last + 1;
    if (n >= 1 && n <= total) {
      intent.current = 0;
      void load(n, side, active.current!.signal);
    }
  }
  useEffect(() => {
    const check = () => {
      if (!root.current || !pages.length || location.hash) return;
      const line = bar.current!.getBoundingClientRect().bottom;
      const rect = root.current.getBoundingClientRect();
      let max = 0,
        num = current.current;
      root.current
        .querySelectorAll<HTMLElement>("[data-page]")
        .forEach((el) => {
          const b = el.getBoundingClientRect(),
            h = Math.min(innerHeight, b.bottom) - Math.max(line, b.top);
          if (h > max) {
            max = h;
            num = Number(el.dataset.page);
          }
        });
      if (num !== current.current && document.activeElement !== field.current) {
        current.current = num;
        to(String(num));
        navigate({ ...p, page: num });
      }
      if (intent.current > 0 && rect.bottom < innerHeight + 150 && !errors.next)
        adjacent("next");
      if (intent.current < 0 && rect.top > line - 150 && !errors.prev)
        adjacent("prev");
    };
    let y = 0;
    const direct = (d: number) => {
      intent.current = Math.sign(d);
      anchor.current = null;
      check();
    };
    const wheel = (e: WheelEvent) => direct(e.deltaY);
    const key = (e: KeyboardEvent) => {
      if (["ArrowDown", "PageDown", "End", " "].includes(e.key)) direct(1);
      if (["ArrowUp", "PageUp", "Home"].includes(e.key)) direct(-1);
    };
    const start = (e: TouchEvent) => {
      y = e.touches[0].clientY;
    };
    const move = (e: TouchEvent) => direct(y - e.touches[0].clientY);
    const events = {
      wheel,
      keydown: key,
      touchstart: start,
      touchmove: move,
      scroll: check,
    };
    for (const [k, f] of Object.entries(events))
      window.addEventListener(k, f as EventListener, { passive: true });
    const ob = new ResizeObserver(adjust);
    ob.observe(root.current!);
    check();
    return () => {
      ob.disconnect();
      for (const [k, f] of Object.entries(events))
        window.removeEventListener(k, f as EventListener);
    };
  }, [pages, plots, busy, errors, p]);
  function go() {
    if (!/^[1-9]\d*$/.test(jump) || +jump > total) {
      warn("请输入 1～" + total + " 的整数页码");
      field.current?.focus();
      return;
    }
    update({ page: +jump }, true);
  }
  const optionsFor = (key: string): Row[] => opts.data?.[options[key]] || [];
  const dropdown = (k: string, o: Row, on: (v: string) => void) => (
    <select
      aria-label={names[k]}
      key={k}
      value={o[k] || ""}
      onChange={(e) => on(e.target.value)}
    >
      <option value="">{names[k]}不限</option>
      {optionsFor(k).map((x) => (
        <option key={x.value} value={x.value}>
          {x.label}
        </option>
      ))}
    </select>
  );
  const filters = Object.keys(names).filter((k) => p[k]);
  const chosen: string[] = p.types?.split(",").filter(Boolean) || [];
  const maxDate = new Date().toLocaleDateString("sv-SE", {
    timeZone: "Asia/Shanghai",
  });
  const range =
    (draft.min_return || draft.max_return) && draft.as_of > maxDate
      ? "截止日不能晚于今天"
      : rangeError(draft.min_return || "", draft.max_return || "");
  const resetMore = Object.fromEntries(more.map((k) => [k, ""]));
  return (
    <>
      <Nav />
      <main className="main market">
        <div className="between heading">
          <h1>基金市场</h1>
          <Refresh
            busy={busy}
            onClick={() => {
              refreshed.current = true;
              update({ page: current.current });
            }}
          />
        </div>
        <section className="panel filter">
          <div className="row">
            <div className="seg">
              {Object.entries(views).map(([k, name]) => (
                <button
                  key={k}
                  aria-pressed={p.view === k}
                  onClick={() => {
                    search("");
                    expand(false);
                    update({ view: k }, false, true);
                  }}
                >
                  {name}
                </button>
              ))}
            </div>
            {isCat ? (
              <form
                className="lookup"
                onSubmit={(e) => {
                  e.preventDefault();
                  update({ q: keyword.trim() });
                }}
              >
                <Search size={16} />
                <input
                  maxLength={60}
                  value={keyword}
                  placeholder="按名称、代码或拼音筛选"
                  onChange={(e) => search(e.target.value)}
                />
                <button>搜索</button>
              </form>
            ) : (
              <Lookup choose={(c) => openFund(c, p.period)} />
            )}
            <Period value={p.period} set={(period) => update({ period })} />
          </div>
          <div className="row filterRow">
            {isCat ? (
              <>
                <select
                  aria-label="目录类型"
                  value={p.type || ""}
                  onChange={(e) => update({ type: e.target.value })}
                >
                  <option value="">全部类型</option>
                  {catalog.data?.categories.map((x: Row) => (
                    <option key={x.name} value={x.name}>
                      {x.name} ({x.count})
                    </option>
                  ))}
                </select>
                <small>按代码升序</small>
              </>
            ) : (
              <>
                {isRank && (
                  <>
                    <Chips
                      options={types}
                      values={chosen}
                      set={(v) => update({ types: v.join(",") })}
                    />
                    {dropdown("company", p, (company) => update({ company }))}
                  </>
                )}
                <div className="row tight right">
                  <select
                    aria-label="排序字段"
                    value={p.sort}
                    onChange={(e) => update({ sort: e.target.value })}
                  >
                    {Object.entries(sorts(p.view)).map(([k, v]) => (
                      <option value={k} key={k}>
                        {v}
                      </option>
                    ))}
                  </select>
                  <button
                    onClick={() =>
                      update({ order: p.order === "asc" ? "desc" : "asc" })
                    }
                  >
                    {p.order === "desc" ? (
                      <ArrowDown size={14} />
                    ) : (
                      <ArrowUp size={14} />
                    )}
                    {p.order === "desc" ? "降序" : "升序"}
                  </button>
                  {isRank && (
                    <button
                      aria-expanded={advanced}
                      onClick={() => expand(!advanced)}
                    >
                      <SlidersHorizontal size={15} />
                      更多筛选
                    </button>
                  )}
                </div>
              </>
            )}
          </div>
          {advanced && isRank && (
            <div className="row advanced">
              {more
                .slice(0, 4)
                .map((k) =>
                  dropdown(k, draft, (v) => edit({ ...draft, [k]: v })),
                )}
              <Range
                name="涨幅 %"
                v={[draft.min_return || "", draft.max_return || ""]}
                set={([min_return, max_return]) =>
                  edit({ ...draft, min_return, max_return })
                }
              />
              <label>
                截止日{" "}
                <input
                  type="date"
                  max={new Date().toLocaleDateString("sv-SE", {
                    timeZone: "Asia/Shanghai",
                  })}
                  disabled={!draft.min_return && !draft.max_return}
                  value={draft.as_of || ""}
                  onChange={(e) => edit({ ...draft, as_of: e.target.value })}
                />
              </label>
              <button onClick={() => update(resetMore)}>重置更多筛选</button>
              <button
                className="primary"
                disabled={!!range}
                onClick={() =>
                  update(Object.fromEntries(more.map((k) => [k, draft[k]])))
                }
              >
                应用筛选
              </button>
              <Fault error={range} />
            </div>
          )}
          {(filters.length > 0 || chosen.length > 0) && (
            <div className="row tags">
              {chosen.map((k) => (
                <button
                  key={k}
                  onClick={() =>
                    update({ types: chosen.filter((x) => x !== k).join(",") })
                  }
                >
                  {types[k as keyof typeof types]}
                  <X size={12} />
                </button>
              ))}
              {filters.map((k) => (
                <button
                  key={k}
                  onClick={() => {
                    if (k === "q") search("");
                    update({ [k]: "" });
                  }}
                >
                  {names[k]}{" "}
                  {optionsFor(k).find((x) => x.value === p[k])?.label || p[k]}
                  <X size={12} />
                </button>
              ))}
              <button
                onClick={() => {
                  search("");
                  update({
                    ...resetMore,
                    types: "",
                    company: "",
                    q: "",
                    type: "",
                  });
                }}
              >
                清空条件
              </button>
            </div>
          )}
          <Fault error={opts.error} retry={opts.retry} />
          <Fault error={catalog.error} retry={catalog.retry} />
          <div className="between source">
            <small>
              目录 {catalog.data?.catalog_total?.toLocaleString() || "—"}{" "}
              只　·　{meta?.source_label || "天天基金公开目录"}　·　
              {isCat
                ? "计算收益"
                : isRank
                  ? "披露涨幅，曲线为复权收益"
                  : "曲线与回撤按万份收益估算"}
              {meta?.range_start_date &&
                "　" + meta.range_start_date + " 至 " + meta.range_end_date}
            </small>
            <small>
              {meta?.fetched_at_utc &&
                "获取于 " + formatTime(meta.fetched_at_utc)}
            </small>
          </div>
        </section>
        <div className="between pager" ref={bar}>
          <div className="row tight">
            <strong>{meta?.total?.toLocaleString() ?? "—"} 只</strong>
            <small>
              已载入 {first || "—"}
              {last > first ? "–" + last : ""} 页
            </small>
            <small>
              曲线 {ready.length - bad}/{all.length}
              {bad > 0 ? " · " + bad + " 失败" : ""}
            </small>
          </div>
          <form
            className="row tight"
            onSubmit={(e) => {
              e.preventDefault();
              go();
            }}
          >
            <select
              aria-label="每页条数"
              value={p.size}
              onChange={(e) => update({ size: +e.target.value })}
            >
              <option value={12}>12 只 / 页</option>
              <option value={24}>24 只 / 页</option>
            </select>
            <input
              aria-label="页码"
              ref={field}
              value={jump}
              disabled={!total}
              onChange={(e) => to(e.target.value)}
            />
            <small>/ {total} 页</small>
            <button disabled={!total}>跳转</button>
          </form>
          <Fault error={invalid} />
        </div>
        <Fault error={errors.main} retry={() => bump(nonce + 1)} />
        {meta && !meta.total && (
          <div className="panel empty">没有匹配基金，请调整筛选条件</div>
        )}
        {first > 1 && (
          <div className="edge">
            <Fault error={errors.prev} />
            <button
              onClick={() => adjacent("prev")}
              disabled={busy || ready.length < all.length}
            >
              {errors.prev ? "重试" : "加载"}上一页
            </button>
          </div>
        )}
        <div ref={root} className="waterfall">
          {!pages.length && busy && (
            <div className="columns">
              {Array.from({ length: columns }, (_, i) => (
                <div className="skeleton" key={i} />
              ))}
            </div>
          )}
          {pages.map((pg) => (
            <CardPage
              key={pg.page + "-" + columns}
              pg={pg}
              columns={columns}
              render={(r) => (
                <Card
                  key={r.code}
                  r={r}
                  p={p}
                  data={plots[r.code]}
                  retry={() => {
                    plot((old) => {
                      const x = { ...old };
                      delete x[r.code];
                      return x;
                    });
                    fetchPlot(r.code, active.current!.signal, true);
                  }}
                />
              )}
            />
          ))}
        </div>
        {pages.length > 0 && (
          <div className="edge">
            <Fault error={errors.next} />
            {last < total ? (
              <button
                onClick={() => adjacent("next")}
                disabled={busy || ready.length < all.length}
              >
                {busy ? "正在载入…" : errors.next ? "重试下一页" : "加载下一页"}
              </button>
            ) : (
              <small>已到末页</small>
            )}
          </div>
        )}
      </main>
    </>
  );
}

// Measure each new page once, before paint. Late history results must never reorder cards.
function CardPage({
  pg,
  columns,
  render,
}: {
  pg: Page;
  columns: number;
  render: (r: Row) => React.ReactNode;
}) {
  const node = useRef<HTMLDivElement>(null);
  const [layout, place] = useState<number[]>(() =>
    pg.items.map((_, i) => i % columns),
  );
  useLayoutEffect(() => {
    const heights = Array(columns).fill(0);
    const sizes = new Map(
      Array.from(node.current!.querySelectorAll<HTMLElement>("article")).map(
        (el) => [el.dataset.code, el.getBoundingClientRect().height],
      ),
    );
    place(
      pg.items.map((item) => {
        const j = heights.indexOf(Math.min(...heights));
        heights[j] += (sizes.get(item.code) || 0) + 16;
        return j;
      }),
    );
  }, [pg, columns]);
  return (
    <div ref={node} className="columns" data-page={pg.page}>
      {Array.from({ length: columns }, (_, j) => (
        <div className="column" key={j}>
          {pg.items.filter((_, i) => layout[i] === j).map(render)}
        </div>
      ))}
    </div>
  );
}
