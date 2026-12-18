import { useState, useRef, useId, useLayoutEffect } from "react";
import { type Row, fmt, validNumber } from "./api";
export function Spark({ points }: { points: (number | null)[] }) {
  const values = points.filter(validNumber) as number[];
  const lo = Math.min(0, ...values),
    hi = Math.max(0, ...values);
  const y = (n: number) => 30 - (26 * (n - lo)) / Math.max(0.0001, hi - lo);
  return (
    <svg viewBox="0 0 100 34" width="100" aria-label="类目中位走势">
      <path d={"M2 " + y(0) + "H98"} stroke="#cdd3e0" strokeWidth=".8" />
      <path
        fill="none"
        stroke="#5866bc"
        strokeWidth="1.8"
        d={points
          .map((v, i) =>
            v == null
              ? ""
              : (i && points[i - 1] != null ? "L" : "M") +
                (2 + (96 * i) / Math.max(1, points.length - 1)) +
                " " +
                y(v),
          )
          .join(" ")}
      />
    </svg>
  );
}
type Point = { date: string; y: number; lo?: number; hi?: number };
export function Chart({
  history,
  future = [],
  mode = "detail",
  nav = false,
  band = true,
}: {
  history: Row[];
  future?: Row[];
  mode?: "card" | "detail" | "preview";
  nav?: boolean;
  band?: boolean;
}) {
  const wrap = useRef<HTMLDivElement>(null),
    [width, setWidth] = useState(760),
    [hover, setHover] = useState<number | null>(null);
  const id = useId().replace(/:/g, "");
  useLayoutEffect(() => {
    const observer = new ResizeObserver(([e]) =>
      setWidth(Math.max(280, e.contentRect.width)),
    );
    observer.observe(wrap.current!);
    return () => observer.disconnect();
  }, []);
  const card = mode === "card",
    preview = mode === "preview";
  const [W, H, left, right, top, bottom] = card
    ? [340, 108, 3, 337, 10, 98]
    : preview
      ? [760, 340, 65, 736, 34, 286]
      : [
          width,
          width < 500 ? 218 : 262,
          50,
          width - 12,
          18,
          width < 500 ? 186 : 230,
        ];
  const points: Point[] = history
    .filter((p) => validNumber(nav ? p.unit_nav : p.return_pct))
    .map((p) => ({ date: p.date, y: Number(nav ? p.unit_nav : p.return_pct) }));
  if (!points.length) return <small>暂无有效历史</small>;
  const start = points.length - 1,
    last = points[start].y;
  for (const f of future) {
    const [lo, y, hi] = (nav ? f.nav : f.return_pct).map((v: number) =>
      preview ? v : 100 * ((1 + last / 100) * (1 + v / 100) - 1),
    );
    points.push({ date: f.date, y, lo, hi });
  }
  const all = points.flatMap((p) =>
    p.lo != null && band ? [p.y, p.lo, p.hi!] : [p.y],
  );
  if (!preview) all.push(0);
  let low = Math.min(...all),
    high = Math.max(...all);
  const pad = preview
    ? Math.max(high - low, nav ? Math.abs(last) * 0.001 : 0.1) * 0.13
    : Math.max(card ? 0.015 : 0.02, (high - low) * 0.09);
  low -= pad;
  high += pad;
  const n = points.length - 1;
  const X = points.map(
    (p, i) =>
      left +
      (right - left) *
        (card
          ? (Date.parse(p.date) - Date.parse(points[0].date)) /
            Math.max(1, Date.parse(points[n].date) - Date.parse(points[0].date))
          : i / Math.max(1, n)),
  );
  const Y = (v: number) => bottom - ((v - low) * (bottom - top)) / (high - low);
  const line = (a: number, b: number, k: "y" | "lo" | "hi" = "y") =>
    Array.from({ length: Math.abs(a - b) + 1 }, (_, j) => {
      const i = a + Math.sign(b - a) * j;
      return X[i].toFixed(2) + "," + Y(points[i][k] ?? points[i].y).toFixed(2);
    }).join(" ");
  const past = line(0, start),
    boundary = X[start],
    value = (v: number) => fmt(v, nav ? 4 : 2, !nav) + (nav ? "" : "%");
  const active = hover == null ? null : points[hover];
  const color = preview ? "#6967d2" : "#6451bc";
  return (
    <div ref={wrap} className={"chart " + mode}>
      <svg
        tabIndex={0}
        role="img"
        aria-label="走势，使用左右键查看逐日数值"
        xmlns="http://www.w3.org/2000/svg"
        viewBox={"0 0 " + W + " " + H}
        onPointerMove={(e) => {
          const box = e.currentTarget.getBoundingClientRect(),
            x = ((e.clientX - box.left) * W) / box.width;
          setHover(
            X.reduce(
              (best, v, i) =>
                Math.abs(x - v) < Math.abs(x - X[best]) ? i : best,
              0,
            ),
          );
        }}
        onPointerLeave={() => setHover(null)}
        onBlur={() => setHover(null)}
        onKeyDown={(e) => {
          if (e.key === "Escape" && active) {
            e.preventDefault();
            e.stopPropagation();
            setHover(null);
          }
          if (e.key === "ArrowLeft" || e.key === "ArrowRight") {
            e.preventDefault();
            setHover((i) =>
              Math.max(
                0,
                Math.min(
                  n,
                  (i ?? (e.key === "ArrowLeft" ? n + 1 : -1)) +
                    (e.key === "ArrowRight" ? 1 : -1),
                ),
              ),
            );
          }
        }}
      >
        <defs>
          <linearGradient id={id} x1="0" y1="0" x2="0" y2="1">
            <stop stopColor="#6277df" stopOpacity=".21" />
            <stop offset="1" stopColor="#6277df" stopOpacity=".015" />
          </linearGradient>
        </defs>
        {!card && (
          <>
            {n > start && (
              <rect
                x={boundary}
                y={top}
                width={right - boundary}
                height={bottom - top}
                fill="#f5f4fd"
              />
            )}
            {[0, 1, 2, 3, 4].map((j) => (
              <g key={j}>
                <path
                  stroke="#e7ebf3"
                  d={
                    "M" +
                    left +
                    " " +
                    (top + ((bottom - top) * j) / 4) +
                    "H" +
                    right
                  }
                />
                <text
                  fill="#737c91"
                  x={left - 6}
                  y={top + 4 + ((bottom - top) * j) / 4}
                  textAnchor="end"
                  fontSize={preview ? 13 : 11}
                >
                  {fmt(high - ((high - low) * j) / 4, nav ? 4 : 1)}
                  {!nav && "%"}
                </text>
              </g>
            ))}
            {[0, n].map((i) => (
              <text
                key={i}
                x={X[i]}
                y={bottom + 20}
                fontSize={preview ? 14 : 11}
                textAnchor={i ? "end" : "start"}
                fill="#747d92"
              >
                {points[i].date}
              </text>
            ))}
            {n > start && (
              <>
                <path
                  stroke="#9189cb"
                  strokeDasharray="4 4"
                  d={"M" + boundary + " " + top + "V" + bottom}
                />
                <text
                  x={boundary - 4}
                  y={top + 10}
                  textAnchor="end"
                  fontSize={preview ? 14 : 11}
                  fill={color}
                >
                  预测起点
                </text>
                {band && (
                  <polygon
                    fill="#dedcfb"
                    points={line(start, n, "hi") + " " + line(n, start, "lo")}
                  />
                )}
                <polyline
                  points={line(start, n)}
                  stroke={color}
                  fill="none"
                  strokeWidth={preview ? 2.1 : 2.6}
                  strokeDasharray="5 3"
                />
              </>
            )}
          </>
        )}
        {!nav || preview ? (
          <path
            d={"M" + left + " " + Y(nav ? last : 0) + "H" + right}
            stroke="#cdd4e3"
            strokeDasharray="3 4"
          />
        ) : null}
        {card && (
          <polygon
            fill={"url(#" + id + ")"}
            points={
              past + " " + right + "," + bottom + " " + left + "," + bottom
            }
          />
        )}
        <polyline
          points={past}
          fill="none"
          stroke={card ? "#6277df" : preview ? "#4f607b" : "#285a80"}
          strokeWidth={card ? 1.9 : preview ? 1.8 : 2.3}
          strokeLinejoin="round"
        />
        {card && <circle cx={boundary} cy={Y(last)} r="3" fill="#6277df" />}
        {active && (
          <g data-hover="">
            <path
              d={
                "M" +
                X[hover!] +
                " " +
                top +
                "V" +
                bottom +
                "M" +
                left +
                " " +
                Y(active.y) +
                "H" +
                right
              }
              stroke="#8791af"
              strokeDasharray="3 3"
            />
            <circle
              cx={X[hover!]}
              cy={Y(active.y)}
              r={4}
              stroke="white"
              strokeWidth={1.5}
              fill="#475add"
            />
          </g>
        )}
      </svg>
      {active && (
        <div
          role="status"
          className="tip"
          style={X[hover!] > W / 2 ? { left: 4 } : { right: 4 }}
        >
          {active.date}　{value(active.y)}
          {active.lo != null && (
            <>
              <br />
              {value(active.lo)} ～ {value(active.hi!)}
              <br />
              实际值待披露
            </>
          )}
        </div>
      )}
    </div>
  );
}
