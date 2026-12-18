import { test, expect } from "@playwright/test";
test("四页布局和主流程", async ({ page }) => {
  const errors: string[] = [];
  page.on("pageerror", (error) => errors.push(error.message));
  page.on("console", (m) => {
    if (m.type() === "error") console.log(m.text().slice(0, 200));
  });
  for (const [path, ready] of [
    ["overview", ".fundCard .chart"],
    ["watch", "tbody tr"],
    ["forecast", ".previewBox .chart"],
    ["clusters", ".groupCard"],
  ]) {
    await page.goto("/" + path);
    await page.locator(ready).first().waitFor({ timeout: 30000 });
    for (const width of [1440, 390, 768, 1024, 1920]) {
      await page.setViewportSize({ width, height: 910 });
      await page.waitForTimeout(200);
      if (process.env.CAPTURE)
        await page.screenshot({ path: "../work/" + path + width + ".png" });
      const excess = await page.evaluate(
        () => document.documentElement.scrollWidth - window.innerWidth,
      );
      console.log(path, width, excess);
      expect.soft(excess).toBeLessThanOrEqual(1);
    }
    if (path === "overview") {
      await page.locator(".fundLink").first().click();
      await expect(page.locator("dialog .chart")).toBeVisible();
      await page.locator("dialog .watchBtn").click();
      await expect(page.locator("dialog .saved")).toBeVisible();
      await page
        .locator("dialog")
        .getByText("近半年", { exact: true })
        .last()
        .click();
      await page.keyboard.press("Escape");
      await expect(page.locator("dialog")).toHaveCount(0);
      await expect(page.locator("article .saved").first()).toBeVisible();
      await page.getByLabel("页码").fill("8");
      await page.getByLabel("页码").press("Enter");
      await expect(page.locator('[data-page="8"]')).toBeVisible({
        timeout: 30000,
      });
    }
    if (path === "watch") {
      await expect(page.locator("tbody tr")).toHaveCount(2);
      await page.locator("tbody tr .link").first().click();
      await expect(page.getByText(/得分明细/)).toBeVisible();
      await page.keyboard.press("Escape");
    }
    if (path === "forecast") {
      await page.locator("th button").last().click();
      await page.locator(".previewBox summary").click();
      await expect(page.locator(".previewBox tbody tr")).toHaveCount(20);
      await page
        .locator(".ranking")
        .evaluate((el) => el.scrollTo(0, el.scrollHeight));
      await expect(page.getByText(/已载入 200/)).toBeVisible();
    }
    if (path === "clusters") {
      await page.locator("tr .link").first().click();
      await expect(page.locator("dialog h2")).toContainText("持仓披露");
      await expect(page.locator("dialog")).toContainText(
        /当前档案|未取得|没有可核实|暂时无法/,
        { timeout: 60000 },
      );
      if (process.env.CAPTURE)
        await page.screenshot({ path: "../work/report.png" });
    }
  }
  expect(errors).toEqual([]);
});
