import { test, expect } from "@playwright/test";
test("49 只关注先排序再分页，偏好与跨页同步", async ({ page, context }) => {
  const funds = Array.from({ length: 49 }, (_, i) => ({
    code: String(990001 + i),
    name: "样本" + i,
  }));
  const known = new Map(funds.map((x) => [x.code, x.name]));
  await context.route("**/api/catalog/types?**", (r) =>
    r.fulfill({
      json: { types: Object.fromEntries(funds.map((f) => [f.code, "混合型"])) },
    }),
  );
  await context.route("**/api/quotes?**", (r) => {
    const codes = new URL(r.request().url()).searchParams
      .get("codes")!
      .split(",");
    expect(codes.length).toBeLessThanOrEqual(12);
    return r.fulfill({
      json: {
        quotes: codes.map((code) => ({
          code,
          name: known.get(code),
          unit_nav: "1",
          return_1m_pct: String(+code - 990000),
          return_6m_pct: "1",
          return_1y_pct: "0",
        })),
        errors: [],
      },
    });
  });
  await page.addInitScript(
    (f) => localStorage.setItem("fund-watch.v1", JSON.stringify({ funds: f })),
    funds,
  );
  await page.goto("/watch");
  const rows = page.locator("tbody tr");
  await expect(rows).toHaveCount(24);
  await expect(rows.first()).toContainText("990049");
  await page.getByLabel("最低得分").fill("50");
  await expect(rows).toHaveCount(1);
  await page.getByText("重置条件").click();
  await page.getByText("下一页").click();
  await page.getByText("下一页").click();
  await expect(rows).toHaveCount(1);
  const second = await context.newPage();
  await second.goto("/watch");
  await expect(second.locator("tbody tr")).toHaveCount(24);
  await rows
    .first()
    .getByRole("button", { name: /取消关注/ })
    .click();
  await expect(rows).toHaveCount(24);
  await expect(second.getByText(/全部 48 只/)).toBeVisible();
  await page.reload();
  await expect(page.getByText(/全部 48 只/)).toBeVisible();
});
test("市场上下翻页、历史去重和四路并发", async ({ page }) => {
  let inflight = 0,
    peak = 0;
  await page.route("**/api/list?**", (r) => {
    const p = Number(new URL(r.request().url()).searchParams.get("page"));
    const items = Array.from({ length: 12 }, (_, i) => ({
      name: "样本 " + i,
      code: String(900000 + p * 11 + i),
      type: "股票型",
    }));
    return r.fulfill({ json: { items, total: 120, total_pages: 10, page: p } });
  });
  await page.route("**/api/overview/**", async (r) => {
    peak = Math.max(peak, ++inflight);
    await new Promise((ok) => setTimeout(ok, 20));
    inflight--;
    await r.fulfill({
      json: {
        series: {
          actual_start_date: "2026-01-01",
          latest_nav_date: "2026-01-02",
          points: [
            { date: "2026-01-01", return_pct: "0" },
            { date: "2026-01-02", return_pct: "1" },
          ],
        },
      },
    });
  });
  await page.goto("/overview?page=8");
  await expect(page.locator(".fundCard .chart")).toHaveCount(12);
  await page.mouse.wheel(0, 8000);
  await expect(page.locator(".fundCard .chart")).toHaveCount(23);
  await page.mouse.wheel(0, -8000);
  await expect(page.locator(".fundCard .chart")).toHaveCount(34);
  expect(peak).toBeLessThanOrEqual(4);
  const ids = await page
    .locator(".fundCard")
    .evaluateAll((nodes) => nodes.map((n) => n.getAttribute("data-code")));
  expect(new Set(ids).size).toBe(ids.length);
  await page.getByLabel("页码").fill("0");
  await page.getByLabel("页码").press("Enter");
  await expect(page.getByLabel("页码")).toBeFocused();
  await expect(page.getByRole("alert")).toBeVisible();
});
