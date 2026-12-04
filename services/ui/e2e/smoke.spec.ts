import { expect, test } from "@playwright/test";

const IDEA = "A study planner for university students that reads the course outline and builds a weekly revision " +
  "schedule with reminders, so planning revision for many courses is no longer tedious.";

test("register → profile → validate → verdict card", async ({ page }) => {
  const email = `e2e-${Date.now()}@example.com`;

  await page.goto("/register");
  await page.getByLabel("name").fill("E2E Student");
  await page.getByLabel("email").fill(email);
  await page.getByLabel("password").fill("e2e-test-pass");
  await page.getByRole("button", { name: "Create account" }).click();

  // first login → profile wizard
  await expect(page.getByRole("heading", { name: "Tell us about you" })).toBeVisible();
  const skills = page.getByLabel("Skills");
  await skills.fill("python"); await skills.press("Enter");
  await page.getByLabel("Hours per week").fill("10");
  await page.getByLabel("Weeks available").fill("12");
  await page.getByText("Portfolio", { exact: true }).click();
  await page.getByRole("button", { name: "Save profile" }).click();

  // validate an idea
  await expect(page.getByRole("heading", { name: "Validate an idea" })).toBeVisible();
  await page.getByLabel("idea.md").fill(IDEA);
  await page.getByRole("button", { name: "Validate idea" }).click();

  // live run; answer the clarifying question if it is asked; decline a deep search if offered
  const verdict = page.getByTestId("verdict-word");
  const question = page.getByRole("button", { name: /^\d+ hours$/ }).first(); // options depend on the estimate
  const decline = page.getByRole("button", { name: "Decline" });
  await expect(verdict.or(question).or(decline).first()).toBeVisible();
  for (let i = 0; i < 3 && !(await verdict.isVisible()); i++) {
    if (await question.isVisible()) await question.click();
    if (await decline.isVisible()) await decline.click();
    await expect(verdict.or(question).or(decline).first()).toBeVisible();
  }
  await expect(verdict).toBeVisible();
  await expect(verdict).toHaveText(/GO|PIVOT|NO-GO|Not enough evidence/);
  await expect(page.getByTestId("gates").getByRole("listitem")).toHaveCount(4);
  await page.waitForTimeout(1000); // let the verdict reveal finish
  await page.screenshot({ path: "e2e/verdict-card.png", fullPage: true });
});
