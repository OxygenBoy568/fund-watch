import { useEffect, useRef, useState, useLayoutEffect } from "react";
import {
  api,
  type Row,
  query,
  qs,
  fmt,
  tone,
  useDelay,
  useData,
  navigate,
} from "./api";
import {
  Fault,
  Loading,
  StarButton,
  PublicLink,
  Modal,
  Metric,
  Return,
} from "./ui";
import { Chart } from "./Chart";
import { Download } from "lucide-react";
const fields = {
  current_nav: "当前净值",
  predicted_nav: "预测净值",
  delta_nav: "差额",
  predicted_return_pct: "预测收益",
};
let preferences = { nav: true, window: 20, band: true };
function Preview({ path }: { path: string }) {
  const { data, error, retry } = useData(path);
  const [prefs, set] = useState(preferences);
  function update(v: Partial<typeof prefs>) {
    preferences = { ...prefs, ...v };
    set(preferences);
  }
  if (!data) return error ? <Fault error={error} retry={retry} /> : <Loading />;
  const f = data.fund;
  return (
    <>
      <div className="between">
        <h2>{f.name}</h2>
        <StarButton key={f.code} fund={f} />
      </div>
      <small>
        #{f.rank}　{f.code} · {f.category}　{f.nav_date} 披露
      </small>
      <div className="metrics">
        {Object.entries(fields).map(([k, title]) => (
          <Metric key={k} title={title}>
            {k === "predicted_return_pct" ? (
              <Return v={f[k]} />
            ) : (
              <span className={k === "delta_nav" ? tone(f[k]) : ""}>
                {fmt(f[k], 4, k === "delta_nav")}
              </span>
            )}
          </Metric>
        ))}
      </div>
      <div className="between">
        <div className="seg">
          {["单位净值", "累计收益"].map((v, i) => (
            <button
              key={v}
              aria-pressed={prefs.nav === !i}
              onClick={() => update({ nav: !i })}
            >
              {v}
            </button>
          ))}
        </div>
        <div className="seg">
          {[20, 120, 0].map((x) => (
            <button
              key={x}
              aria-pressed={prefs.window === x}
              onClick={() => update({ window: x })}
            >
              {x ? x + " 点" : "全年"}
            </button>
          ))}
        </div>
        <label>
          <input
            type="checkbox"
            checked={prefs.band}
            onChange={(e) => update({ band: e.target.checked })}
          />{" "}
          80% 区间
        </label>
      </div>
      <Chart
        mode="preview"
        history={data.history.slice(-prefs.window)}
        future={data.forecast}
        nav={prefs.nav}
        band={prefs.band}
      />
      <div className="between">
        <b>
          期末净值区间　{fmt(f.lower_nav, 4)} ～ {fmt(f.upper_nav, 4)}
        </b>
        <PublicLink code={f.code} />
      </div>
      <p>
        预测　{data.forecast[0].date} 至 {f.target_date}　·　20 个交易日
        <br />
        输入　{f.lookback_start} 至 {f.nav_date}　·　{f.context_length} 个观测
      </p>
      <small>
        {f.calendar_note}按未来无新增分红、拆分或折算换算。中间 80%
        区间不保证覆盖实际结果。
      </small>
      <details>
        <summary>逐日预测明细（20 日）</summary>
        <table>
          <thead>
            <tr>
              <th>日期</th>
              <th>中位净值</th>
              <th>q10 ～ q90</th>
              <th>累计收益</th>
            </tr>
          </thead>
          <tbody>
            {data.forecast.map((r: Row) => (
              <tr key={r.date}>
                <td>{r.date}</td>
                <td>{fmt(r.nav[1], 4)}</td>
                <td>
                  {fmt(r.nav[0], 4)} ～ {fmt(r.nav[2], 4)}
                </td>
                <td>
                  <Return v={r.return_pct[1]} />
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </details>
    </>
  );
}
function Exclusions({ run, close }: { run: string; close: () => void }) {
  const { data, error, retry } = useData("forecast/excluded?run=" + run);
  return (
    <Modal close={close}>
      <h2>数据排除与推理失败</h2>
      <Fault error={error} retry={retry} />
      {data ? (
        data.items.length ? (
          data.items.map((x: Row) => (
            <p key={x.code}>
              {x.code}　{x.name}　{x.reason}
            </p>
          ))
        ) : (
          <p>没有排除或失败记录</p>
        )
      ) : (
        !error && <Loading />
      )}
    </Modal>
  );
}
export function Forecast({ summary }: { summary: Row }) {
  const run = summary.run_id,
    params = qs();
  const [text, search] = useState(params.get("q") || ""),
    q = useDelay(text.trim());
  const [category, filter] = useState(params.get("category") || "all"),
    [sort, by] = useState(params.get("sort") || "delta_nav"),
    [order, dir] = useState(params.get("order") || "desc");
  const [rows, set] = useState<Row[]>([]),
    [total, count] = useState(0),
    [selected, pick] = useState(""),
    [err, fail] = useState(""),
    [busy, loading] = useState(false),
    [modal, show] = useState(false);
  const [viewport, measure] = useState({ height: 640, top: 0 });
  const box = useRef<HTMLDivElement>(null),
    link = useRef(params.get("fund")),
    ac = useRef<AbortController | null>(null),
    next = useRef<number | null>(0),
    pending = useRef(false);
  const base = { run, sort, order },
    args = { ...base, q, category };
  const key = query(args);
  function choose(c: string) {
    pick(c);
    navigate({ ...args, fund: c });
  }
  async function more() {
    const offset = next.current,
      signal = ac.current!.signal;
    if (offset === null || pending.current) return;
    pending.current = true;
    loading(true);
    fail("");
    try {
      const data = await api(
        "forecast/funds?" + query({ ...args, offset, limit: 100 }),
        signal,
      );
      if (signal.aborted) return;
      if (data.run_id !== run || data.offset !== offset)
        throw Error("批次或偏移发生变化，请重试");
      next.current = data.next_offset;
      count(data.total);
      set((old) => (offset === 0 ? data.items : [...old, ...data.items]));
      if (!offset) {
        choose(data.total ? link.current || data.items[0].code : "");
        link.current = null;
      }
    } catch (e) {
      if (!signal.aborted) fail((e as Error).message);
    } finally {
      if (!signal.aborted) {
        pending.current = false;
        loading(false);
      }
    }
  }
  useLayoutEffect(() => {
    ac.current = new AbortController();
    next.current = 0;
    pending.current = false;
    box.current!.scrollTop = 0;
    set([]);
    count(0);
    pick("");
    void more();
    return () => ac.current?.abort();
  }, [key]);
  useEffect(() => {
    const el = box.current!;
    const update = () =>
      measure({ height: el.clientHeight, top: el.scrollTop });
    const observer = new ResizeObserver(update);
    observer.observe(el);
    el.addEventListener("scroll", update);
    return () => {
      observer.disconnect();
      el.removeEventListener("scroll", update);
    };
  }, []);
  useEffect(() => {
    if (
      !busy &&
      !err &&
      rows.length * 64 - viewport.top - viewport.height < 480
    )
      void more();
  }, [viewport, busy, rows, err]);
  const first = Math.max(0, Math.floor(viewport.top / 64) - 8),
    end = Math.min(rows.length, first + Math.ceil(viewport.height / 64) + 18);
  return (
    <>
      <div className="between tools">
        <div className="row">
          <input
            aria-label="搜索预测排名"
            placeholder="搜索名称或代码"
            maxLength={60}
            value={text}
            onChange={(e) => search(e.target.value)}
          />
          <select
            aria-label="预测类别"
            value={category}
            onChange={(e) => filter(e.target.value)}
          >
            <option value="all">全部类别</option>
            {Object.keys(summary.categories).map((k) => (
              <option key={k}>{k}</option>
            ))}
          </select>
          <small>
            已载入 {rows.length} / {total}
          </small>
        </div>
        <div className="row">
          <button onClick={() => show(true)}>查看排除记录</button>
          <a
            className="button"
            href={"/api/forecast/export/ranking.csv?" + query(base)}
          >
            <Download size={15} />
            导出全部 CSV
          </a>
        </div>
      </div>
      <div className="forecastScroll">
        <div className="forecastGrid">
          <section className="panel ranking" ref={box}>
            <table>
              <thead>
                <tr>
                  <th>排名</th>
                  <th>基金</th>
                  {Object.entries(fields).map(([k, v]) => (
                    <th
                      key={k}
                      aria-sort={
                        sort === k
                          ? order === "asc"
                            ? "ascending"
                            : "descending"
                          : undefined
                      }
                    >
                      <button
                        onClick={() => {
                          by(k);
                          dir(sort === k && order === "desc" ? "asc" : "desc");
                        }}
                      >
                        {v}
                        {k === sort && (order === "desc" ? "↓" : "↑")}
                      </button>
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody>
                <tr aria-hidden="true" style={{ height: first * 64 }} />
                {rows.slice(first, end).map((r) => (
                  <tr
                    key={r.code}
                    aria-selected={selected === r.code}
                    tabIndex={0}
                    onKeyDown={(e) => {
                      if (e.key === "Enter") choose(r.code);
                    }}
                    onClick={() => choose(r.code)}
                  >
                    <td>{r.rank}</td>
                    <td title={r.name}>
                      <b>{r.name}</b>
                      <small>
                        {r.code} · {r.category}
                      </small>
                    </td>
                    <td>{fmt(r.current_nav, 4)}</td>
                    <td>{fmt(r.predicted_nav, 4)}</td>
                    <td className={tone(r.delta_nav)}>
                      {fmt(r.delta_nav, 4, true)}
                    </td>
                    <td>
                      <Return v={r.predicted_return_pct} />
                    </td>
                  </tr>
                ))}
                <tr
                  aria-hidden="true"
                  style={{ height: Math.max(0, rows.length - end) * 64 }}
                />
              </tbody>
            </table>
            {busy ? (
              <Loading />
            ) : err ? (
              <Fault error={err} retry={more} />
            ) : (
              <div className="edge">
                {!total
                  ? "没有匹配项"
                  : rows.length === total
                    ? "已到底 · 共 " + total + " 只"
                    : "继续下滑加载"}
              </div>
            )}
          </section>
          <section className="panel previewBox">
            {selected ? (
              <Preview
                path={"forecast/funds/" + selected + "?" + query(base)}
              />
            ) : (
              <div className="empty">请选择基金</div>
            )}
          </section>
        </div>
      </div>
      {modal && <Exclusions run={run} close={() => show(false)} />}
    </>
  );
}
