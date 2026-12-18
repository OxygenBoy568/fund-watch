import { useEffect, useState, useRef } from "react";
import { type Row, api, query, fmt, openFund, useDelay } from "./api";
import { change, useWatch } from "./watchlist";
import { compare, inside, score, formatScore } from "./score";
import {
  Fault,
  Lookup,
  StarButton,
  Nav,
  Range,
  Refresh,
  Chips,
  Return,
  rangeError,
  WeightsBox,
  getWeights,
  Loading,
  Modal,
} from "./ui";
const types =
  "股票型 混合型 债券型 指数型 货币型 QDII FOF 商品 REITs 其他 未分类".split(
    " ",
  );
const fields: Record<string, string> = {
  score: "综合得分",
  order: "关注顺序",
  name: "基金名称",
  unit_nav: "单位净值",
  daily_return_pct: "日涨跌",
  return_1m_pct: "近一月",
  return_6m_pct: "近半年",
  return_1y_pct: "近一年",
};
const metrics = Object.keys(fields).slice(3);
const cache = new Map<string, { until: number; value: Row }>();
const collator = new Intl.Collator("zh-CN", { numeric: true });
function group(t: string) {
  if (!t) return "未分类";
  if (/reits/i.test(t)) return "REITs";
  return types.find((x) => t.startsWith(x)) || "其他";
}
export function Watch() {
  const store = useWatch(),
    [text, search] = useState(""),
    q = useDelay(text.trim().toLowerCase());
  const [sort, by] = useState("score"),
    [desc, down] = useState(true),
    [chosen, choose] = useState<string[]>([]),
    [period, periodTo] = useState("6m");
  const [weights, apply] = useState(getWeights),
    [scores, limit] = useState(["", ""]),
    [values, range] = useState(["", ""]);
  const [page, to] = useState(1),
    [quotes, put] = useState<Record<string, Row>>({}),
    [classes, save] = useState<Record<string, string>>({});
  const [status, progress] = useState(""),
    [error, fail] = useState(""),
    [version, bump] = useState(0),
    [detail, explain] = useState<Row>(),
    [adding, setAdding] = useState(false);
  const locate = useRef(""),
    force = useRef(false);
  const codes = store.funds.map((x) => x.code).join(",");
  const invalid =
    rangeError(...(scores as [string, string])) ||
    rangeError(...(values as [string, string]));
  const lightweight =
    ["order", "name"].includes(sort) && ![...scores, ...values].some(Boolean);
  useEffect(() => {
    if (!codes) return;
    const ac = new AbortController();
    async function load() {
      const all = codes.split(","),
        out: Record<string, string> = {};
      for (let i = 0; i < all.length; i += 256)
        Object.assign(
          out,
          (
            await api(
              "catalog/types?codes=" + all.slice(i, i + 256).join(","),
              ac.signal,
            )
          ).types,
        );
      if (!ac.signal.aborted) save(out);
    }
    load().catch((e) => {
      if (!ac.signal.aborted) fail(e.message);
    });
    return () => ac.abort();
  }, [codes, version]);
  function compareRows(a: Row, b: Row) {
    if (sort === "score")
      return (
        compare(a.score.total, b.score.total) || a.code.localeCompare(b.code)
      );
    const x = metrics.includes(sort) ? a.quote[sort] : a[sort],
      y = metrics.includes(sort) ? b.quote[sort] : b[sort];
    if (x == null || y == null)
      return x == null && y == null
        ? a.code.localeCompare(b.code)
        : x == null
          ? 1
          : -1;
    return (
      (desc ? -1 : 1) *
        (sort === "name" ? collator.compare(x, y) : Number(x) - Number(y)) ||
      a.code.localeCompare(b.code)
    );
  }
  const candidates = store.funds.filter(
    (f) =>
      (!q || f.name.toLowerCase().includes(q) || f.code.includes(q)) &&
      (!chosen.length || chosen.includes(group(classes[f.code]))),
  );
  const rows = candidates
    .map((f) => {
      const quote = quotes[f.code] || {};
      return {
        ...f,
        quote,
        score: score(
          metrics.slice(2).map((k) => quote[k]),
          weights,
        ),
      };
    })
    .filter((r) => {
      if (invalid) return true;
      const x = r.quote["return_" + period + "_pct"];
      return (
        inside(r.score.total, scores[0], scores[1]) &&
        (!values.some(Boolean) ||
          (x != null &&
            (!values[0] || +x >= +values[0]) &&
            (!values[1] || +x <= +values[1])))
      );
    })
    .sort(compareRows);
  const pages = Math.max(1, Math.ceil(rows.length / 24)),
    current = Math.min(page, pages),
    visible = rows.slice((current - 1) * 24, current * 24);
  const required = (lightweight ? visible : candidates)
    .map((f) => f.code)
    .join(",");
  useEffect(() => {
    const ac = new AbortController();
    const wanted = required ? required.split(",") : [];
    const missing: string[] = [],
      out: Record<string, Row> = {};
    wanted.forEach((c) => {
      const item = cache.get(c);
      if (!force.current && item && item.until > Date.now())
        out[c] = item.value;
      else missing.push(c);
    });
    const refresh = force.current;
    force.current = false;
    async function load() {
      for (let i = 0; i < missing.length; i += 12) {
        progress("行情 " + Object.keys(out).length + " / " + wanted.length);
        const chunk = missing.slice(i, i + 12);
        const r = await api(
          "quotes?" +
            query({ codes: chunk.join(","), refresh: refresh ? 1 : undefined }),
          ac.signal,
        );
        if (ac.signal.aborted) return;
        for (const f of [...r.quotes, ...r.errors]) {
          cache.set(f.code, {
            value: f,
            until: Date.now() + (f.error ? 30000 : 300000),
          });
          out[f.code] = f;
        }
      }
      if (ac.signal.aborted) return;
      put(out);
      progress("");
      const updates = store.funds
        .filter((x) => out[x.code]?.name && x.name !== out[x.code].name)
        .map((x) => ({
          kind: "rename" as const,
          code: x.code,
          name: out[x.code].name,
        }));
      if (updates.length) void change(updates).catch(() => {});
    }
    load().catch((e) => {
      if (!ac.signal.aborted) {
        fail(e.message);
        progress("");
      }
    });
    return () => ac.abort();
  }, [required, version]);
  useEffect(() => {
    if (!status && page > pages) to(pages);
    if (
      locate.current &&
      !status &&
      (!chosen.length || classes[locate.current]) &&
      (lightweight || quotes[locate.current])
    ) {
      const i = rows.findIndex((r) => r.code === locate.current);
      if (i >= 0) to(1 + Math.floor(i / 24));
      locate.current = "";
    }
  }, [status, quotes, classes, codes, pages, page]);
  useEffect(
    () => to(1),
    [q, chosen, scores, values, period, sort, desc, weights],
  );
  function order(key: string) {
    by(key);
    down(
      key === "score" ||
        (key === sort ? !desc : !["order", "name"].includes(key)),
    );
    to(1);
  }
  function reset() {
    search("");
    choose([]);
    range(["", ""]);
    limit(["", ""]);
    periodTo("6m");
    order("score");
  }
  function refresh() {
    fail("");
    for (const code of codes.split(",")) cache.delete(code);
    force.current = true;
    bump(version + 1);
  }
  async function add(code: string) {
    if (adding) return;
    setAdding(true);
    fail("");
    try {
      if (!store.funds.some((x) => x.code === code)) {
        const data = await api("quotes?codes=" + code);
        if (!data.quotes.length)
          throw Error(data.errors[0]?.error || "基金代码无效");
        const f = data.quotes[0];
        cache.set(code, { value: f, until: Date.now() + 300000 });
        await change({ code, name: f.name, kind: "add" });
      } else await change({ code, kind: "select" });
      locate.current = code;
      const i = rows.findIndex((r) => r.code === code);
      if (i >= 0) {
        to(1 + Math.floor(i / 24));
        locate.current = "";
      }
      openFund(code, store.period);
    } catch (e) {
      fail((e as Error).message);
    } finally {
      setAdding(false);
    }
  }
  function open(c: string) {
    void change({ kind: "select", code: c }).catch(() => {});
    openFund(c, store.period);
  }
  return (
    <>
      <Nav>
        <div className="watchSide">
          <h3>添加关注</h3>
          <Lookup add choose={add} />
          {adding && <small>正在核验…</small>}
          <div className="watchList">
            {visible.map((r) => (
              <div
                key={r.code}
                className={
                  "sideItem " + (store.selected === r.code ? "selected" : "")
                }
              >
                <button onClick={() => open(r.code)}>
                  <span>{r.name}</span>
                  <small>
                    {r.code}　<Return v={r.quote.daily_return_pct} />
                  </small>
                </button>
                <StarButton fund={r} compact remove />
              </div>
            ))}
          </div>
        </div>
      </Nav>
      <main className="main">
        <div className="between heading">
          <h1>我的关注</h1>
          <Refresh onClick={refresh} busy={!!status} />
        </div>
        <section className="panel filter">
          <div className="row">
            <input
              placeholder="搜索已关注名称或代码"
              maxLength={100}
              value={text}
              onChange={(e) => search(e.target.value)}
            />
            <select
              aria-label="排序字段"
              value={sort}
              onChange={(e) => order(e.target.value)}
            >
              {Object.entries(fields).map(([k, v]) => (
                <option key={k} value={k}>
                  {v}
                </option>
              ))}
            </select>
            <button disabled={sort === "score"} onClick={() => order(sort)}>
              {desc ? "↓ 降序" : "↑ 升序"}
            </button>
            <button className="right" onClick={reset}>
              重置条件
            </button>
          </div>
          <Chips
            options={Object.fromEntries(types.map((t) => [t, t]))}
            values={chosen}
            set={choose}
          />
          <div className="row">
            <select
              aria-label="筛选区间"
              value={period}
              onChange={(e) => periodTo(e.target.value)}
            >
              <option value="6m">近半年</option>
              <option value="1y">近一年</option>
            </select>
            <Range name="涨幅 %" v={values} set={range} />
            <Range name="得分" v={scores} set={limit} />
          </div>
          <WeightsBox
            weights={weights}
            apply={(w) => {
              apply(w);
              order("score");
            }}
          />
          <Fault error={invalid} />
        </section>
        <Fault error={error} retry={refresh} />
        <div className="between pager">
          <span>
            全部 {store.funds.length} 只　匹配 {rows.length} 只　
            {rows.length > 0 &&
              (current - 1) * 24 +
                1 +
                "–" +
                Math.min(current * 24, rows.length)}
            　{status}
          </span>
          <div className="row">
            <button disabled={current === 1} onClick={() => to(current - 1)}>
              上一页
            </button>
            {current} / {pages}
            <button
              disabled={current === pages}
              onClick={() => to(current + 1)}
            >
              下一页
            </button>
          </div>
        </div>
        <section className="panel tableWrap">
          {!store.ready || (status && !lightweight) ? (
            <Loading text={status || "读取关注名单…"} />
          ) : !visible.length ? (
            <div className="empty">
              {store.funds.length
                ? "没有匹配项，请调整条件"
                : "在添加关注中输入六位代码或名称，开始跟踪基金"}
            </div>
          ) : (
            <table>
              <thead>
                <tr>
                  {["name", ...metrics, "date", "score", "actions"].map((k) => (
                    <th
                      key={k}
                      aria-sort={
                        sort === k
                          ? desc
                            ? "descending"
                            : "ascending"
                          : undefined
                      }
                    >
                      {fields[k] ? (
                        <button onClick={() => order(k)}>
                          {fields[k]}
                          {sort === k && (desc ? " ↓" : " ↑")}
                        </button>
                      ) : k === "date" ? (
                        "净值日期"
                      ) : (
                        "操作"
                      )}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {visible.map((r) => (
                  <tr
                    key={r.code}
                    className={store.selected === r.code ? "selected" : ""}
                    tabIndex={0}
                    onClick={() => open(r.code)}
                    onKeyDown={(e) => {
                      if (
                        e.target === e.currentTarget &&
                        ["Enter", " "].includes(e.key)
                      ) {
                        e.preventDefault();
                        open(r.code);
                      }
                    }}
                  >
                    <td>
                      <b>{r.name}</b>
                      <small>
                        {r.code} · {classes[r.code] || "—"}
                      </small>
                      {r.quote.error && (
                        <button
                          title={r.quote.error}
                          onClick={(e) => {
                            e.stopPropagation();
                            refresh();
                          }}
                        >
                          行情失败 · 重试
                        </button>
                      )}
                    </td>
                    {metrics.map((k) => (
                      <td key={k}>
                        {k === "unit_nav" ? (
                          fmt(r.quote[k], 4)
                        ) : (
                          <Return v={r.quote[k]} />
                        )}
                      </td>
                    ))}
                    <td>{r.quote.nav_date || "—"}</td>
                    <td>
                      <button
                        className="link"
                        onClick={(e) => {
                          e.stopPropagation();
                          explain(r);
                        }}
                      >
                        {formatScore(r.score.total)}
                      </button>
                    </td>
                    <td>
                      <StarButton fund={r} compact remove />
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </section>
        {detail && (
          <Modal close={() => explain(undefined)}>
            <h2>{detail.name} · 得分明细</h2>
            <div className="metrics">
              {metrics.slice(2).map((k, i) => (
                <div key={k}>
                  {fields[k]} {detail.quote[k] ?? "—"} × {weights[i]}
                  <h3>{detail.score.parts[i]} 分</h3>
                </div>
              ))}
            </div>
            综合得分　{formatScore(detail.score.total)}
          </Modal>
        )}
      </main>
    </>
  );
}
