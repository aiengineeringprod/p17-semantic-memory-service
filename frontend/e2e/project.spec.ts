import { expect, test } from "@playwright/test";
import type { Page } from "@playwright/test";
import { fileURLToPath } from "node:url";
import { join } from "node:path";

const screenshotDirectory = process.env.P17_SCREENSHOT_DIR ||
  fileURLToPath(new URL("../../docs/screenshots", import.meta.url));
const SLOT = "demo.leave.rate";
const FACT = "Employees accrue 1.5 days of annual leave per month of service. Contact hr@example.com for exceptions.";
const TRACKS = ["About this Project", "Writes & Idempotency", "Scoped Recall", "Contradictions & Confidence", "Security & Tenant Isolation"];

/** Writes one fact through the UI and waits for the API to answer, so the outcome text is real. */
async function saveFact(page: Page, content: string, slot: string, confidence: number): Promise<void> {
  const answered = page.waitForResponse((response) =>
    response.request().method() === "POST" && new URL(response.url()).pathname === "/api/v1/memories");
  await page.getByLabel("Fact", { exact: true }).fill(content);
  await page.getByLabel("Fact slot").fill(slot);
  await page.getByLabel("Confidence").fill(String(confidence));
  await page.getByRole("button", { name: "Save memory", exact: true }).click();
  expect((await answered).status()).toBeLessThan(300);
  await expect(page.getByLabel("Fact", { exact: true })).toHaveValue("");
}

test("writes, replays, recalls on the memory map, audits and documents the running service", async ({ page }) => {
  const key = process.env.P17_API_KEY;
  if (!key) throw new Error("P17_API_KEY is required for end-to-end testing");
  const failures: string[] = [];
  page.on("pageerror", (error) => failures.push(error.message));

  await page.goto("/");
  await page.getByLabel("API key", { exact: true }).fill(key);
  await page.getByRole("button", { name: "Connect", exact: true }).click();
  await expect(page.getByText("Connected workspace")).toBeVisible();

  await saveFact(page, FACT, SLOT, 0.9);
  await expect(page.getByRole("status")).toContainText(/Created/);
  await expect(page.locator(".mini-metrics")).toContainText("email");
  await page.getByRole("button", { name: "Replay same request", exact: true }).click();
  await expect(page.getByRole("status")).toContainText("Replayed");
  await saveFact(page, "Receipts are required for expenses above 25 dollars. Email finance@example.com with questions.", "demo.expense.receipts", 0.8);
  await saveFact(page, "Travel needs pre-approval from the line manager before booking.", "", 0.7);
  await saveFact(page, "The office is closed on public holidays unless a team rota says otherwise.", "", 0.6);
  await expect(page.getByRole("status")).toContainText(/Created/);
  await page.screenshot({ path: join(screenshotDirectory, "write-memory.png"), fullPage: true });

  await page.getByRole("button", { name: "Recall", exact: true }).click();
  await page.getByLabel("Recall query").fill("How is annual leave accrued?");
  await page.locator("form.search-form").getByRole("button", { name: "Recall", exact: true }).click();
  await expect(page.locator(".hit-card").first()).toContainText("annual leave");
  await expect(page.locator(".hit-card .score-row strong").first()).toHaveText(/^-?\d\.\d{3}$/);
  await expect(page.locator(".map-point")).toHaveCount(4);
  await expect(page.locator(".map-point.is-hit")).toHaveCount(3);
  await page.screenshot({ path: join(screenshotDirectory, "recall-map.png"), fullPage: true });

  await page.getByRole("button", { name: "Memory Store", exact: true }).click();
  await expect(page.locator(".history-layout .history-table")).toContainText(SLOT);
  await page.getByRole("button", { name: SLOT, exact: true }).click();
  await expect(page.locator(".memory-content")).toContainText("1.5 days");
  await expect(page.locator(".detail-list")).toContainText("email");
  await expect(page.getByRole("heading", { name: "Latest decisions in this tenant" })).toBeVisible();
  await page.screenshot({ path: join(screenshotDirectory, "memory-store.png"), fullPage: true });

  await page.getByRole("button", { name: "About this Project", exact: true }).click();
  await expect(page.getByRole("heading", { name: /Reusable facts, scoped before ranking/ })).toBeVisible();
  await page.screenshot({ path: join(screenshotDirectory, "knowledge-base.png"), fullPage: true });
  await page.getByRole("button", { name: "Code Explained", exact: true }).click();
  await expect(page.locator(".source-code")).toContainText("class MemoryService");
  await page.getByRole("button", { name: "Term Glossary", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Idempotency-Key", exact: true })).toBeVisible();
  await page.getByRole("button", { name: "Tools & Frameworks", exact: true }).click();
  await expect(page.getByRole("heading", { name: "FastAPI + Pydantic v2", exact: true })).toBeVisible();

  await page.getByRole("button", { name: "API Explorer", exact: true }).click();
  await expect(page.locator(".api-list")).toContainText("/api/v1/recall");
  await page.getByRole("button", { name: "Show interactive Swagger" }).click();
  await expect(page.frameLocator("iframe").locator(".swagger-ui")).toBeVisible();
  await page.screenshot({ path: join(screenshotDirectory, "api-explorer.png"), fullPage: true });

  await page.getByRole("button", { name: "Check My Understanding", exact: true }).click();
  for (const track of TRACKS) {
    await page.locator(".tabs").getByRole("button", { name: track, exact: true }).click();
    await expect(page.locator(".question")).toHaveCount(7);
    for (let index = 0; index < 7; index += 1) {
      await page.locator("article.question").nth(index).getByRole("button").first().click();
    }
    await page.getByRole("button", { name: "Check all 7 answers" }).click();
    await expect(page.getByRole("status")).toContainText("/ 7 correct");
  }
  await page.locator(".tabs").getByRole("button", { name: TRACKS[0], exact: true }).click();
  await page.screenshot({ path: join(screenshotDirectory, "understanding.png"), fullPage: true });

  await page.setViewportSize({ width: 390, height: 844 });
  await page.getByRole("button", { name: "Recall", exact: true }).click();
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
  await page.screenshot({ path: join(screenshotDirectory, "mobile.png"), fullPage: true });
  await page.setViewportSize({ width: 1440, height: 1100 });

  await page.getByRole("button", { name: "Disconnect", exact: true }).click();
  await expect(page.getByLabel("API key", { exact: true })).toBeVisible();
  expect(failures).toEqual([]);
});
