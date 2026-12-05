import { expect, test } from "@playwright/test";

test("landing page links into the terminal", async ({ page }) => {
  await page.goto("/");
  await expect(page.getByRole("heading", { level: 1 })).toContainText("out-of-");
  await page.getByRole("link", { name: "Open the terminal" }).first().click();
  await expect(page).toHaveURL(/\/app$/);
});

test("demo data → discovery → walk-forward", async ({ page }) => {
  await page.goto("/app/data");
  await page.getByRole("button", { name: /Load demo data/ }).click();
  await expect(page.getByText(/Synthetic demo data loaded/)).toBeVisible();

  await page.goto("/app/discovery");
  await page.getByRole("button", { name: "Run discovery" }).click();
  await expect(page.getByRole("cell", { name: "SYN1/SYN2" })).toBeVisible({ timeout: 60_000 });

  await page.goto("/app/validation");
  await page.getByRole("button", { name: "Run walk-forward" }).click();
  await expect(page.getByText("Out-of-sample Sharpe")).toBeVisible({ timeout: 90_000 });
});
