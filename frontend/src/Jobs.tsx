import { useEffect, useRef, useState } from "react";
import { api, type Row, formatTime, label, query, qs, useData } from "./api";
import { Fault, Nav, Period, page, Loading } from "./ui";
import { Forecast } from "./Forecast";
import { Clusters } from "./Clusters";
const cluster = page === "clusters";
export function Research() {
  const [run, set] = useState(qs().get("run") || ""),
    [version, bump] = useState(0);
  const { data, error, retry } = useData(
    page + "/summary?" + query({ run }),
    version,
  );
  const [task, put] = useState<Row>(),
    [pending, busy] = useState(false),
    [err, fail] = useState(""),
    [warning, warn] = useState("");
  const [pct, rate] = useState("20"),
    [count, target] = useState("50"),
    [reuse, source] = useState(false),
    [period, windowTo] = useState("6m");
  const timer = useRef(0),
    seq = useRef(0);
  const job = task?.job,
    s = job?.status,
    active = !!job?.active,
    disabled = pending || active;
  const id = data?.run_id,
    d = data?.dataset;
  const basePct = data?.sample_percent ?? 20;
  const bounds =
    reuse && id
      ? period === (data?.cluster_period || "1y")
        ? data?.target_range
        : { min: Object.keys(data?.types || {}).length, max: data?.products }
      : null;
  const total = task?.catalog_count ?? data?.catalog ?? d?.catalog_count;
  const ok =
    /^\d+$/.test(pct) &&
    +pct >= 1 &&
    +pct <= 100 &&
    (!cluster ||
      (/^[1-9]\d*$/.test(count) &&
        (!bounds || (+count >= bounds.min && +count <= bounds.max))));
  const issue = s && ["failed", "interrupted"].includes(s.state);
  const complete = s && ["complete", "complete_with_errors"].includes(s.state);
  const done =
    s?.phase === "checking"
      ? s.attempted
      : s?.phase === "inference"
        ? (s.predicted_count || 0) + (s.inference_error_count || 0)
        : s?.done;
  const size =
    s?.phase === "checking"
      ? s.requested_count
      : s?.phase === "inference"
        ? s.fund_count
        : s?.total;
  function view(next: string) {
    const q = qs();
    q.delete("fund");
    if (next) q.set("run", next);
    else q.delete("run");
    history.replaceState({}, "", location.pathname + "?" + q);
    set(next);
    bump((n) => n + 1);
  }
  useEffect(() => {
    if (!data) return;
    if (id && !run) {
      const q = qs();
      q.set("run", id);
      history.replaceState({}, "", location.pathname + "?" + q + location.hash);
    }
    if (cluster) {
      source(!!id);
      rate(String(basePct));
      target(String(data.target_groups || 50));
      windowTo("6m");
    }
  }, [data]);
  function schedule(ms: number) {
    clearTimeout(timer.current);
    timer.current = window.setTimeout(poll, ms);
  }
  async function poll() {
    if (document.hidden) return;
    const n = ++seq.current;
    try {
      const x = await api(page + "/jobs");
      if (n !== seq.current) return;
      put(x);
      warn("");
      schedule(cluster ? 3000 : x.job?.active ? 5000 : 15000);
    } catch {
      if (n === seq.current) {
        warn("任务状态读取失败，将自动重试");
        schedule(cluster ? 3000 : 5000);
      }
    }
  }
  useEffect(() => {
    void poll();
    document.addEventListener("visibilitychange", poll);
    return () => {
      seq.current++;
      clearTimeout(timer.current);
      document.removeEventListener("visibilitychange", poll);
    };
  }, []);
  async function launch() {
    if (!ok || disabled) return;
    busy(true);
    fail("");
    seq.current++;
    try {
      const body: Row = { sample_percent: +pct };
      if (cluster)
        Object.assign(body, {
          cluster_period: period,
          target_groups: +count,
          ...(reuse ? { base_run: id } : {}),
        });
      const result = await api(page + "/jobs", undefined, body);
      put({ ...task, job: result.job });
      schedule(cluster ? 3000 : 5000);
    } catch (e) {
      fail((e as Error).message);
      schedule(3000);
    } finally {
      busy(false);
    }
  }
  return (
    <>
      <Nav />
      <main className="research">
        <div className="between heading">
          <h1>{cluster ? "走势归类" : "单月预测"}</h1>
          <button onClick={() => view("")}>读取最新结果</button>
        </div>
        <section className="panel jobs">
          <fieldset className="row" disabled={disabled || !data}>
            {cluster && (
              <>
                <select
                  aria-label="样本来源"
                  value={reuse ? "base" : "new"}
                  onChange={(e) => {
                    source(e.target.value === "base");
                    if (e.target.value === "base") rate(String(basePct));
                  }}
                >
                  <option value="new">更新市场样本</option>
                  {id && <option value="base">沿用当前批次</option>}
                </select>
                <label>
                  目标类目{" "}
                  <input
                    aria-label="目标类目"
                    className="short"
                    inputMode="numeric"
                    value={active ? job.target_groups : count}
                    onChange={(e) => target(e.target.value)}
                  />
                </label>
                {bounds && (
                  <small>
                    {bounds.min}～{bounds.max} 类
                  </small>
                )}
                <span>归类区间</span>
                <Period
                  value={active ? job.cluster_period : period}
                  set={windowTo}
                />
              </>
            )}
            <span>抽样率</span>
            <div className="seg">
              {[5, 10, 20, 50, 100].map((n) => (
                <button
                  disabled={reuse}
                  key={n}
                  aria-pressed={n === (active ? job.sample_percent : +pct)}
                  onClick={() => rate(String(n))}
                >
                  {n}%
                </button>
              ))}
            </div>
            <label>
              <input
                className="short"
                aria-label="自定义抽样率"
                disabled={reuse}
                value={active ? job.sample_percent : pct}
                onChange={(e) => rate(e.target.value)}
              />{" "}
              %
            </label>
            {!cluster && (
              <small>
                {total && ok
                  ? "约检查 " +
                    Math.round(
                      (total * (active ? job.sample_percent : +pct)) / 100,
                    ) +
                    " 只"
                  : "启动后确定数量"}
              </small>
            )}
            <button className="primary right" disabled={!ok} onClick={launch}>
              {disabled ? "任务运行中…" : cluster ? "重新归类" : "发起预测"}
            </button>
          </fieldset>
          <Fault
            error={
              !ok
                ? "请输入 1～100 的整数抽样率" +
                  (cluster ? "及有效范围内的目标类目数" : "")
                : err || warning
            }
          />
          {job && (!complete || job.run_id !== id) && (
            <div
              className={"jobStatus row " + (issue ? "error" : "")}
              role="status"
            >
              <b>{s.message}</b>{" "}
              {cluster &&
                label(job.cluster_period) +
                  " · " +
                  job.target_groups +
                  " 类 · "}
              {job.sample_percent}%　{s.as_of}
              {active && (
                <>
                  <progress
                    max={size || undefined}
                    value={size ? done : undefined}
                  />
                  {size > 0 && done + " / " + size}
                </>
              )}
              {s.attempted != null && (
                <small>
                  检查 {s.attempted}　排除 {s.excluded_count ?? 0}　成功{" "}
                  {s.predicted_count ?? s.fund_count}　失败{" "}
                  {s.inference_error_count ?? 0}
                </small>
              )}
              {complete && (
                <button className="primary" onClick={() => view(job.run_id)}>
                  {cluster ? "查看新归类" : "查看新结果"}
                </button>
              )}
            </div>
          )}
        </section>
        <Fault error={error} retry={retry} />
        {!data ? (
          !error && <Loading />
        ) : !id ? (
          <section className="panel empty start">
            <h2>{cluster ? "等待首次归类" : "等待首次预测"}</h2>
            <p>
              {cluster
                ? "选择市场样本、计算区间与类目数，生成可对比的走势分组。"
                : "Chronos-2 将使用完整一年净值预测未来 20 个交易日。选择抽样率后点击「发起预测」。"}
            </p>
          </section>
        ) : (
          <>
            <div className="summary">
              {cluster ? (
                <>
                  <b>{label(data.cluster_period || "1y")}归类</b>参考日{" "}
                  {data.as_of}　目录 {data.catalog}　抽样 {basePct}% ·{" "}
                  {data.sampled} 只　可用 {data.codes} 份额 / {data.products}{" "}
                  产品　目标 {data.target_groups} 类 · 实际 {data.major_groups}{" "}
                  类
                </>
              ) : (
                <>
                  <b>Chronos-2</b>
                  {formatTime(data.generated_at)} 北京时间　参考 {d.as_of} →{" "}
                  {d.target_dates.at(-1)}　观测 {d.context_min}～{d.context_max}
                  　成功 {data.forecast_count}/{d.requested_count}　排除{" "}
                  {d.excluded_count}　失败 {data.inference_error_count}
                </>
              )}
            </div>
            {cluster ? (
              <Clusters key={id} summary={data} />
            ) : (
              <Forecast key={id} summary={data} />
            )}
          </>
        )}
      </main>
    </>
  );
}
