import { useEffect, useState } from "react";
import { Download } from "lucide-react";
import { api, type Row, fmt, openFund, qs } from "./api";
import {
  Fault,
  Loading,
  Metric,
  Modal,
  Period,
  PublicLink,
  Return,
  StarButton,
  page,
} from "./ui";
import { change } from "./watchlist";
import { Chart } from "./Chart";
function selection() {
  const p = location.hash ? new URLSearchParams(location.hash.slice(1)) : qs();
  const c = p.get("fund") || "";
  return {
    code: page !== "forecast" && /^\d{6}$/.test(c) ? c : "",
    period: p.get("period") === "6m" ? "6m" : "1y",
  };
}
function close() {
  if (history.state?.modal) {
    history.back();
    return;
  }
  const u = new URL(location.href);
  u.hash = "";
  u.searchParams.delete("fund");
  history.replaceState({}, "", u);
  window.dispatchEvent(new Event("fund"));
}
function download(c: string, period: string) {
  const el = document
    .querySelector(".chart.detail svg")!
    .cloneNode(true) as SVGSVGElement;
  el.querySelector("[data-hover]")?.remove();
  const link = document.createElement("a");
  link.href = URL.createObjectURL(
    new Blob([new XMLSerializer().serializeToString(el)], {
      type: "image/svg+xml",
    }),
  );
  link.download = c + "_" + period + ".svg";
  link.click();
  setTimeout(() => URL.revokeObjectURL(link.href), 1000);
}
function Detail({ code, period }: { code: string; period: string }) {
  const [data, set] = useState<Row>(),
    [job, setJob] = useState<Row>(),
    [err, fail] = useState(""),
    [retry, reload] = useState(0);
  useEffect(() => {
    const ac = new AbortController();
    let timer = 0;
    const path = "fund-details/" + code;
    fail("");
    setJob(undefined);
    async function run() {
      try {
        const info = await api(path, ac.signal, { refresh: retry > 0 });
        if (ac.signal.aborted) return;
        set(info);
        setJob(info.job);
        const poll = async (j: Row) => {
          if (ac.signal.aborted) return;
          try {
            const next = await api(path + "/jobs/" + j.id, ac.signal);
            if (ac.signal.aborted) return;
            setJob(next);
            schedule(next);
          } catch (e) {
            if (!ac.signal.aborted)
              setJob({ state: "failed", message: (e as Error).message });
          }
        };
        function schedule(j: Row) {
          if (["queued", "running"].includes(j.state))
            timer = window.setTimeout(() => poll(j), 1000);
        }
        schedule(info.job);
      } catch (e) {
        if (!ac.signal.aborted) fail((e as Error).message);
      }
    }
    void run();
    return () => {
      ac.abort();
      clearTimeout(timer);
    };
  }, [code, retry]);
  const q = data?.quote,
    s = data?.series[period],
    money = data?.kind === "money";
  const good =
    job?.state === "complete" &&
    job.nav_date === q?.nav_date &&
    s?.latest_nav_date === job.nav_date;
  const end = good ? job?.forecast.at(-1) : null;
  return (
    <Modal close={close}>
      {err && <Fault error={err} retry={() => reload(retry + 1)} />}
      {!q ? (
        !err && <Loading />
      ) : (
        <>
          <div className="row modalTitle">
            <h2>{q.name}</h2>
            <StarButton fund={q} />
          </div>
          <small>
            {code}　{q.nav_date} 披露　
            {money
              ? "万份收益 " + fmt(q.income_per_10k, 4) + " 元"
              : "单位净值 " + fmt(q.unit_nav, 4)}
          </small>
          <div className="metrics">
            {(money
              ? ["七日年化", "近一月", "近半年", "近一年"]
              : ["日涨跌", "近一月", "近半年", "近一年"]
            ).map((v, i) => (
              <Metric title={v} key={v}>
                <Return
                  v={
                    [
                      money ? q.annualized_7d_pct : q.daily_return_pct,
                      q.return_1m_pct,
                      q.return_6m_pct,
                      q.return_1y_pct,
                    ][i]
                  }
                />
              </Metric>
            ))}
          </div>
          <div className="between">
            <h3>{money ? "万份收益复利估算" : "复权累计收益"}</h3>
            <Period
              value={period}
              set={(v) => {
                openFund(code, v);
                void change({ kind: "period", code: v }).catch(() => {});
              }}
            />
          </div>
          {s ? (
            <>
              <div className="legend">
                历史走势 {good && <span>预测中位数 · 80% 区间</span>}
              </div>
              <Chart history={s.points} future={good ? job?.forecast : []} />
              <small>
                {s.actual_start_date} 至 {s.latest_nav_date}　
                {!s.complete_window && "历史不足完整区间 · "}累计{" "}
                <Return v={s.end_return_pct} />
                　最大回撤 {s.max_drawdown_pct}%
              </small>
            </>
          ) : (
            <Fault error="暂无可用历史数据" retry={() => reload(retry + 1)} />
          )}
          <section className="notice">
            <b>Chronos-2 · 未来 20 个交易日</b>
            {end ? (
              <>
                <div className="metrics">
                  <Metric title="目标日期">{end.date}</Metric>
                  <Metric title="预测净值">{fmt(end.nav[1], 4)}</Metric>
                  <Metric title="未来累计收益">
                    <Return v={end.return_pct[1]} />
                  </Metric>
                  <Metric title="80% 净值区间">
                    {fmt(end.nav[0], 4)}～{fmt(end.nav[2], 4)}
                  </Metric>
                </div>
                <small>{job?.calendar_note}模型区间不保证覆盖实际结果。</small>
              </>
            ) : (
              <p>
                {job?.state === "complete"
                  ? "预测与历史净值日不一致，已暂停拼接"
                  : job?.message || "正在检查净值…"}{" "}
                {job?.state === "failed" && (
                  <button onClick={() => reload(retry + 1)}>重试预测</button>
                )}
              </p>
            )}
          </section>
          <div className="between">
            <PublicLink code={code} />
            <button disabled={!s} onClick={() => download(code, period)}>
              <Download size={15} />
              下载 SVG
            </button>
          </div>
        </>
      )}
    </Modal>
  );
}
export function DetailHost() {
  const [current, set] = useState(selection);
  useEffect(() => {
    const sync = () => set(selection());
    const events = ["popstate", "fund", "hashchange"];
    events.forEach((k) => window.addEventListener(k, sync));
    return () => events.forEach((k) => window.removeEventListener(k, sync));
  }, []);
  return current.code ? <Detail key={current.code} {...current} /> : null;
}
