import { useState, useLayoutEffect, useRef, useEffect } from "react";
import { api, type Row, query, fmt, useData, label } from "./api";
import { score, inside, compare, formatScore, periods } from "./score";
import {
  Fault,
  Loading,
  Modal,
  Range,
  WeightsBox,
  getWeights,
  rangeError,
  Period,
  Return,
  FundLink,
  Chips,
} from "./ui";
import { Spark } from "./Chart";

function usePages(
  key: string,
  url: (offset: number) => string,
  first?: (r: Row) => void,
  fullSize?: number,
) {
  const [rows, set] = useState<Row[]>([]),
    [err, fail] = useState(""),
    [busy, loading] = useState(false),
    [total, count] = useState(0);
  const offset = useRef<number | null>(0),
    pending = useRef(false),
    ac = useRef<AbortController | null>(null),
    box = useRef<HTMLDivElement>(null);
  async function more() {
    if (!key || pending.current || offset.current === null) return;
    pending.current = true;
    const i = offset.current,
      signal = ac.current!.signal;
    loading(true);
    fail("");
    try {
      const data = await api(url(i), signal);
      if (signal.aborted) return;
      set((old) => (i ? [...old, ...data.items] : data.items));
      if (!i && data.items.length) first?.(data.items[0]);
      offset.current = fullSize
        ? i + 50 < fullSize
          ? i + 50
          : null
        : data.next;
      count(fullSize ?? data.total);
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
    pending.current = false;
    offset.current = 0;
    set([]);
    count(0);
    fail("");
    loading(false);
    if (box.current) box.current.scrollTop = 0;
    void more();
    return () => ac.current?.abort();
  }, [key]);
  function check() {
    const el = box.current;
    if (el && !err && el.scrollHeight - el.scrollTop - el.clientHeight < 120)
      void more();
  }
  useEffect(() => {
    check();
  }, [rows, busy]);
  return {
    rows,
    props: { ref: box, onScroll: check },
    footer: err ? (
      <Fault error={err} retry={more} />
    ) : busy ? (
      <Loading />
    ) : key && offset.current === null ? (
      <div className="edge">共 {total} 条</div>
    ) : null,
  };
}
function Holdings({
  member,
  path,
  close,
}: {
  member: Row;
  path: string;
  close: () => void;
}) {
  const { data, error, retry } = useData(path);
  const [i, select] = useState(0);
  const item = data?.periods[i];
  const tabs = {
    allocations: "资产配置",
    buckets: "券种配置",
    bonds: "前五大债券",
    stocks: "前十大股票",
    full_stocks: "完整股票明细",
    industries: "披露行业配置",
  };
  return (
    <Modal close={close}>
      <h2>{member.name} · 持仓披露</h2>
      <small>
        {member.code}　{data && "截止 " + data.as_of}
      </small>
      <Fault error={error} retry={retry} />
      {!data ? (
        !error && <Loading />
      ) : (
        <>
          <p>
            当前档案跟踪指数　{data.index || "—"}　
            <a
              className="link"
              href={data.source}
              target="_blank"
              rel="noreferrer"
            >
              公开持仓资料 ↗
            </a>
          </p>
          <Fault error={data.warnings.join(" · ")} />
          {!item ? (
            <div className="empty">截止日前没有可核实的定期报告</div>
          ) : (
            <>
              <div className="seg">
                {data.periods.map((p: Row, j: number) => (
                  <button
                    key={p.period}
                    aria-pressed={i === j}
                    onClick={() => select(j)}
                  >
                    {p.period}
                  </button>
                ))}
              </div>
              {Object.values(item.reports).map((v: any) => (
                <p key={v.id}>
                  <a
                    className="link"
                    href={v.url}
                    target="_blank"
                    rel="noreferrer"
                  >
                    {v.title} ↗ PDF
                  </a>
                  　公告于 {v.published}
                </p>
              ))}
              {item.target_code && (
                <p>
                  目标 ETF　{item.target_code} {item.target_etf}
                </p>
              )}
              <small>
                比例为占基金净资产比，券种“其中”项已包含在上位项中。
              </small>
              <Fault error={item.warnings.join(" · ")} />
              {Object.entries(tabs).map(([k, v]) => (
                <details key={k} open={k === "allocations" || k === "stocks"}>
                  <summary>
                    {v} · {item[k]?.length || 0} 条
                  </summary>
                  {item[k]?.length ? (
                    <table>
                      <thead>
                        <tr>
                          <th>名称</th>
                          <th>代码</th>
                          <th>占比</th>
                        </tr>
                      </thead>
                      <tbody>
                        {item[k].map((x: Row, j: number) => (
                          <tr key={j}>
                            <td>{x.name}</td>
                            <td>{x.code || "—"}</td>
                            <td>
                              {x.weight == null ? "—" : fmt(x.weight) + "%"}
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  ) : (
                    <small>未取得该项</small>
                  )}
                </details>
              ))}
            </>
          )}
        </>
      )}
    </Modal>
  );
}
export function Clusters({ summary }: { summary: Row }) {
  const run = summary.run_id,
    base = { run, level: "major" };
  const { data, error, retry } = useData(
    "clusters/group-metrics?" + query(base),
  );
  const [types, filter] = useState<string[]>([]),
    [period, change] = useState("1y"),
    [multi, setMulti] = useState(false),
    [weights, apply] = useState(getWeights),
    [bounds, limit] = useState(["", ""]);
  const [order, dir] = useState("score"),
    [memberSort, sort] = useState("6m-desc"),
    [active, pick] = useState<Row>(),
    [member, report] = useState<Row>();
  const invalid = rangeError(bounds[0], bounds[1]);
  const metrics = (data?.items || ([] as Row[]))
    .map((x: Row) => ({
      ...x,
      score: score(
        periods.map((k) => x[k]),
        weights,
      ).total,
    }))
    .filter(
      (x: Row) =>
        (!types.length || types.includes(x.type)) &&
        (!multi || x.count > 1) &&
        !invalid &&
        inside(x.score, ...(bounds as [string, string])),
    )
    .sort((x: Row, y: Row) => {
      const a = x[period],
        b = y[period];
      return (
        (order === "score"
          ? compare(x.score, y.score)
          : a == null || b == null
            ? a == null && b == null
              ? 0
              : a == null
                ? 1
                : -1
            : (a - b) * (order === "desc" ? -1 : 1)) || x.id.localeCompare(y.id)
      );
    }) as Row[];
  const scores = new Map(metrics.map((x) => [x.id, x.score]));
  const key = JSON.stringify([
    types,
    period,
    order,
    multi,
    weights,
    bounds,
    data?.items.length,
  ]);
  useLayoutEffect(() => {
    pick(undefined);
    report(undefined);
  }, [key]);
  const left = usePages(
    metrics.length ? key : "",
    (offset) =>
      "clusters/groups?" +
      query({
        ...base,
        period,
        ids: metrics
          .slice(offset, offset + 50)
          .map((x) => x.id)
          .join(","),
        limit: 50,
      }),
    pick,
    metrics.length,
  );
  const [field, direction] = memberSort.split("-");
  const group = "clusters/groups/" + active?.id + "/";
  const right = usePages(
    active ? active.id + memberSort : "",
    (offset) =>
      group +
      "members?" +
      query({ ...base, offset, limit: 30, sort: field, order: direction }),
  );
  return (
    <>
      <section className="panel browse">
        <div className="row">
          <Chips
            options={Object.fromEntries(
              Object.keys(summary.types).map((t) => [t, t]),
            )}
            values={types}
            set={filter}
          />
          <label>
            <input
              type="checkbox"
              checked={multi}
              onChange={(e) => setMulti(e.target.checked)}
            />{" "}
            仅看含多只基金的类目
          </label>
        </div>
        <div className="row">
          <Period value={period} set={change} />
          <select
            aria-label="类目排序"
            value={order}
            onChange={(e) => dir(e.target.value)}
          >
            <option value="score">综合得分 ↓</option>
            <option value="desc">{label(period)}涨幅 ↓</option>
            <option value="asc">{label(period)}涨幅 ↑</option>
          </select>
          <Range name="得分" v={bounds} set={limit} />
          <button onClick={() => limit(["", ""])}>清除范围</button>
          <WeightsBox
            weights={weights}
            apply={(w) => {
              apply(w);
              dir("score");
            }}
          />
          <details>
            <summary>归类口径</summary>
            <p>
              归类依据日收益相关性与月收益平均偏差，再按走势特征合并基础组。代表基金取最靠近加权中心的基础组代表。同一产品已核实的份额只用主份额计算每日收益中位数及评分。预览最多向前沿用
              3
              行净值，计算相似性时不填补。切换预览区间不会改变归属，组内成员未必两两高度相关。
            </p>
          </details>
        </div>
        <Fault error={invalid || error} retry={error ? retry : undefined} />
      </section>
      <div className="clusterGrid">
        <section className="panel groupPanel">
          <div className="panelHeader">
            <h3>
              主要走势 <small>{metrics.length} 类</small>
            </h3>
          </div>
          <div {...left.props} className="scrollPane">
            {!data && !error ? (
              <Loading />
            ) : !metrics.length ? (
              <div className="empty">暂无匹配类目</div>
            ) : (
              left.rows.map((g) => (
                <button
                  className="groupCard"
                  aria-pressed={g.id === active?.id}
                  key={g.id}
                  onClick={() => pick(g)}
                >
                  <div className="between">
                    <strong>{g.name}</strong>
                    <b>{formatScore(scores.get(g.id))} 分</b>
                  </div>
                  <div className="between">
                    <div>
                      {g.representative} · {g.id}
                      <small>
                        {g.count} 产品 / {g.codes} 代码
                      </small>
                    </div>
                    <Spark points={g.chart} />
                  </div>
                  <div className="between">
                    {periods.map((k, i) => (
                      <small key={k}>
                        {["近月", "半年", "一年"][i]} <Return v={g[k]} />
                      </small>
                    ))}
                  </div>
                </button>
              ))
            )}
            {left.footer}
          </div>
        </section>
        <section className="panel groupPanel">
          {active ? (
            <>
              <div className="panelHeader between">
                <div>
                  <h3>{active.name}</h3>
                  <small>
                    {active.count} 产品 · {active.codes} 代码　代表{" "}
                    {active.representative} {active.id}
                  </small>
                </div>
                <select
                  aria-label="成员排序"
                  value={memberSort}
                  onChange={(e) => sort(e.target.value)}
                >
                  {Object.entries({
                    "6m-desc": "半年涨幅 ↓",
                    "6m-asc": "半年涨幅 ↑",
                    "1y-desc": "一年涨幅 ↓",
                    "1y-asc": "一年涨幅 ↑",
                    "corr-desc": "相关性 ↓",
                    "gap-asc": "月偏差 ↑",
                  }).map(([k, v]) => (
                    <option key={k} value={k}>
                      {v}
                    </option>
                  ))}
                </select>
              </div>
              <div {...right.props} className="scrollPane">
                <table>
                  <thead>
                    <tr>
                      {[
                        "基金",
                        "近半年",
                        "近一年",
                        "相关性",
                        "月偏差",
                        "持仓",
                      ].map((k) => (
                        <th key={k}>{k}</th>
                      ))}
                    </tr>
                  </thead>
                  <tbody>
                    {right.rows.map((m) => (
                      <tr key={m.code}>
                        <td>
                          <FundLink fund={m} period={period} />
                          <small>
                            {m.code} · {m.type}
                          </small>
                          <small>
                            {m.code === active.id
                              ? "类目代表"
                              : m.code !== m.primary
                                ? "同产品 " + m.primary
                                : ""}
                          </small>
                        </td>
                        <td>
                          <Return v={m["6m"]} />
                        </td>
                        <td>
                          <Return v={m["1y"]} />
                        </td>
                        <td>{fmt(m.corr, 3)}</td>
                        <td>{m.gap == null ? "—" : fmt(m.gap) + " pp"}</td>
                        <td>
                          <button className="link" onClick={() => report(m)}>
                            持仓
                          </button>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
                {right.footer}
              </div>
            </>
          ) : (
            <div className="empty">请选择左侧走势</div>
          )}
        </section>
      </div>
      {member && (
        <Holdings
          member={member}
          close={() => report(undefined)}
          path={group + "holdings?" + query({ ...base, code: member.code })}
        />
      )}
    </>
  );
}
