import {expect, test, type Page} from "@playwright/test";

async function start(page: Page, fixture = "fixture-standard") {
  await page.goto("/");
  await page.getByRole("button", {name: "New project", exact: true}).click();
  await page.getByLabel("Project name").fill("Browser fixture " + Date.now());
  await page.getByRole("dialog").getByRole("button", {name: "Create project"}).click();
  await expect(page.getByRole("heading", {name: "Task Lab"})).toBeVisible();
  await page.getByLabel("Provider and model").selectOption("fixture:" + fixture);
  await page.getByRole("button", {name: "Start experiment"}).click();
  await expect(page.getByRole("heading", {name: "Evolution Arena"})).toBeVisible();
}

test("create, evolve, inspect, lock, verify, export, and refresh against the API", async ({page}, testInfo) => {
  const errors: string[] = [];
  page.on("pageerror", error => errors.push(error.message));
  await start(page);
  await expect(page.getByText("Awaiting lock", {exact: true})).toBeVisible();
  await expect(page.getByText("FIXTURE / SIMULATED", {exact: true})).toBeVisible();
  await expect(page.getByText("Champion", {exact: true})).toBeVisible();
  await page.screenshot({path: testInfo.outputPath("arena-desktop.png"), fullPage: true});
  await page.getByRole("link", {name: "Inspect evidence"}).click();
  await expect(page.getByRole("heading", {name: "Evidence Inspector"})).toBeVisible();
  await page.getByLabel("Search cases").fill("tc-002");
  await expect(page.getByRole("heading", {name: "tc-002"})).toBeVisible();
  await expect(page.getByText("JSON:", {exact: false})).toBeVisible();
  await expect(page.getByLabel("Evaluation").locator("option").filter({hasText: "Holdout"})).toHaveCount(0);
  await page.getByRole("link", {name: "Final Report", exact: true}).click();
  await expect(page.getByRole("button", {name: "Lock finalist"})).toBeDisabled();
  await page.getByLabel("Confirm this finalist for the sealed holdout.").check();
  await page.getByRole("button", {name: "Lock finalist"}).click();
  await page.getByRole("button", {name: "Run holdout"}).click();
  await expect(page.getByRole("heading", {name: "Paired holdout evidence"})).toBeVisible();
  await expect(page.getByText("+50", {exact: false})).toBeVisible();
  const caseTable = page.getByRole("table", {name: "Holdout outcomes by case"});
  await expect(caseTable.getByRole("row")).toHaveCount(7);
  await caseTable.getByRole("link", {name: "Finalist tc-022 pass", exact: true}).click();
  await expect(page.getByRole("heading", {name: "tc-022", exact: true})).toBeVisible();
  await expect(page.getByLabel("Evaluation").locator("option:checked")).toHaveText(/Holdout · Clarify ambiguity/);
  await page.getByRole("link", {name: "Final Report", exact: true}).click();
  await caseTable.getByRole("link", {name: "Baseline tc-022 non-pass", exact: true}).click();
  await expect(page.getByRole("heading", {name: "tc-022", exact: true})).toBeVisible();
  await expect(page.getByLabel("Evaluation").locator("option:checked")).toHaveText(/Holdout · Baseline/);
  await page.getByRole("link", {name: "Final Report", exact: true}).click();
  const download = page.waitForEvent("download");
  await page.getByRole("link", {name: "Export JSON"}).click();
  expect((await download).suggestedFilename()).toMatch(/^prometheus-.+\.json$/);
  await page.reload();
  await expect(page.getByRole("heading", {name: "Tested prompt"})).toBeVisible();
  await page.setViewportSize({width: 390, height: 844});
  await expect(page.getByRole("link", {name: "Export CSV"})).toBeVisible();
  await page.screenshot({path: testInfo.outputPath("report-narrow.png"), fullPage: true});
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(390);
  expect(errors).toEqual([]);
});

test("no-improvement fixture retains baseline", async ({page}) => {
  await start(page, "fixture-no-improvement");
  await expect(page.getByText("No candidate improved the baseline.")).toBeVisible();
  await page.getByRole("link", {name: "Open final report"}).click();
  await expect(page.getByText("One evaluation will be shared.", {exact: false})).toBeVisible();
});

test("provider errors show incomplete evaluation and prevent a final report", async ({page}) => {
  await start(page, "fixture-provider-error");
  await expect(page.getByText("Baseline incomplete.", {exact: false})).toBeVisible();
  await expect(page.getByText("11 / 12 received")).toBeVisible();
  await page.getByRole("link", {name: "Final Report", exact: true}).click();
  await expect(page.getByRole("heading", {name: "Report pending"})).toBeVisible();
});

test("cancel a slow fixture and preserve state on refresh", async ({page}) => {
  await start(page, "fixture-slow");
  await expect(page.getByText(/[1-9]\d* \/ 120 attempts/)).toBeVisible();
  await page.getByRole("button", {name: "Cancel run"}).click();
  await expect(page.getByText("Canceled", {exact: true})).toBeVisible();
  await page.reload();
  await expect(page.getByText("Canceled", {exact: true})).toBeVisible();
});
