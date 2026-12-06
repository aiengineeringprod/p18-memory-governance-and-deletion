import { expect, test } from "@playwright/test";
import { fileURLToPath } from "node:url";
import { join } from "node:path";

const screenshots = process.env.P18_SCREENSHOT_DIR || fileURLToPath(new URL("../../docs/screenshots", import.meta.url));

test("writes memory, runs a deletion with a receipt, and documents the running application", async ({ page }) => {
  const governanceKey = process.env.P18_GOVERNANCE_KEY;
  if (!governanceKey) throw new Error("P18_GOVERNANCE_KEY is required for end-to-end testing");
  const failures: string[] = [];
  page.on("pageerror", (error) => failures.push(error.message));

  await page.goto("/");
  await page.getByLabel("API key", { exact: true }).fill(governanceKey);
  await page.getByRole("button", { name: "Connect", exact: true }).click();
  await expect(page.getByText("Connected as governance")).toBeVisible();

  // Consented write across four stores.
  const subject = `e2e-${Date.now()}`;
  await page.getByLabel("Subject ID").fill(subject);
  const written = page.waitForResponse((response) =>
    response.request().method() === "POST" && new URL(response.url()).pathname === "/api/v1/memories");
  await page.getByRole("button", { name: "Store with consent", exact: true }).click();
  expect((await written).status()).toBe(201);
  await expect(page.getByText("Copies for this subject")).toBeVisible();
  await page.screenshot({ path: join(screenshots, "memory-ledger.png"), fullPage: true });

  // Animated erasure: request, scope, deletion, verification, receipt.
  await page.getByRole("button", { name: "Erasure Flow", exact: true }).click();
  await page.getByLabel("Erasure subject").fill(subject);
  await page.getByRole("button", { name: "Open request and resolve scope", exact: true }).click();
  await expect(page.locator(".flow-stage.active, .flow-stage.done").first()).toBeVisible({ timeout: 15000 });
  await page.getByRole("button", { name: "Run cascade deletion", exact: true }).click();
  await expect(page.getByTestId("receipt")).toContainText("Verified", { timeout: 20000 });
  await expect(page.locator(".store-row.revealed")).toHaveCount(4);
  await page.screenshot({ path: join(screenshots, "erasure-flow.png"), fullPage: true });

  // Fault drill: the recall cache refuses deletes, so verification finds residue and the request fails.
  const faultSubject = `e2e-fault-${Date.now()}`;
  await page.getByRole("button", { name: "Memory Ledger", exact: true }).click();
  await page.getByLabel("Subject ID").fill(faultSubject);
  await page.getByRole("button", { name: "Store with consent", exact: true }).click();
  await expect(page.getByText("Copies for this subject")).toBeVisible();
  await page.getByRole("button", { name: "Erasure Flow", exact: true }).click();
  await page.getByLabel("Erasure subject").fill(faultSubject);
  await page.getByRole("button", { name: "Open request and resolve scope", exact: true }).click();
  await page.getByLabel("Fault scenario").selectOption("cache_unavailable");
  await page.getByRole("button", { name: "Run cascade deletion", exact: true }).click();
  await expect(page.locator(".error-card")).toContainText("DELETION_INCOMPLETE", { timeout: 20000 });
  await page.getByLabel("Fault scenario").selectOption("none");

  await page.getByRole("button", { name: "Retention & Holds", exact: true }).click();
  await expect(page.getByRole("button", { name: "Verify chain" })).toBeVisible();
  await page.getByRole("button", { name: "Verify chain" }).click();
  await expect(page.getByRole("status")).toContainText("Chain valid", { timeout: 15000 });
  await page.screenshot({ path: join(screenshots, "retention-holds-audit.png"), fullPage: true });

  await page.getByRole("button", { name: "About this Project", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Erasure reaches copies" })).toBeVisible();
  await page.screenshot({ path: join(screenshots, "knowledge-base.png"), fullPage: true });

  await page.getByRole("button", { name: "Check My Understanding", exact: true }).click();
  await expect(page.locator("article.question")).toHaveCount(7);
  for (let index = 0; index < 7; index += 1) {
    await page.locator("article.question").nth(index).getByRole("button").first().click();
  }
  await page.getByRole("button", { name: "Check all 7 answers" }).click();
  await expect(page.getByRole("status")).toContainText("/ 7 correct");
  await page.screenshot({ path: join(screenshots, "understanding.png"), fullPage: true });

  await page.getByRole("button", { name: "API Explorer", exact: true }).click();
  await expect(page.getByText("/api/v1/erasure-requests/{erasure_id}/execute")).toBeVisible();
  await page.screenshot({ path: join(screenshots, "api-explorer.png"), fullPage: true });

  expect(failures).toEqual([]);
});
