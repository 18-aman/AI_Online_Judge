import AxeBuilder from "@axe-core/playwright";
import { expect, test, type Page } from "@playwright/test";

// Accessibility checks against the same throwaway stack as judge.spec.ts.
const ADMIN = { email: "admin@e2e.test", password: "E2e-admin-pass1" };
const PLAYER = { email: "player@e2e.test", password: "E2e-player-pass1" };

async function signIn(page: Page, who = PLAYER) {
  await page.goto("/login");
  await page.getByPlaceholder("you@example.com").fill(who.email);
  await page.getByPlaceholder("Enter your password").fill(who.password);
  await page.getByRole("button", { name: /Sign in/ }).click();
  await expect(page).not.toHaveURL(/\/login/);
}

// Serious and critical WCAG 2.1 A/AA problems fail the test. Monaco is a third-party
// widget with its own accessibility mode, so it is left out of the scan.
async function expectAccessible(page: Page, where: string) {
  await page.waitForLoadState("networkidle");
  // Buttons fade between colours; scanning mid-fade measures a blend that no one reads.
  await page.waitForFunction(() => document.getAnimations().every(a => !(a instanceof CSSTransition) || a.playState !== "running"));
  const { violations } = await new AxeBuilder({ page })
    .withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa"])
    .exclude(".monaco-editor")
    .analyze();
  const serious = violations.filter(v => v.impact === "serious" || v.impact === "critical");
  expect(serious.map(v => `${where}: ${v.id} (${v.help}) at ${v.nodes.map(n => n.target.join(" ")).join(", ")}`)).toEqual([]);
}

test("pages have no serious accessibility violations", async ({ page }) => {
  await page.goto("/login");
  await expectAccessible(page, "sign in");
  await signIn(page);
  await expectAccessible(page, "catalog");
  await page.getByRole("link", { name: "Pair sum", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Pair sum", level: 1 })).toBeVisible();
  for (const panel of ["Console", "History", "Coach", "Interview", "Discuss", "Insights"]) {
    await page.getByRole("button", { name: panel, exact: true }).click();
    await expectAccessible(page, `problem ${panel}`);
  }
  for (const path of ["/contests", "/leaderboard", "/profile"]) {
    await page.goto(path);
    await expectAccessible(page, path);
  }
});

test("admin console tabs have no serious accessibility violations", async ({ page }) => {
  await signIn(page, ADMIN);
  await page.goto("/admin");
  for (const tab of ["Create New Problem", "Test Case & Checker Engine", "Performance", "Rejudge", "Editorials"]) {
    await page.getByRole("button", { name: tab, exact: true }).click();
    await expect(page.getByRole("button", { name: tab, exact: true })).toHaveAttribute("aria-pressed", "true");
    await expectAccessible(page, `admin ${tab}`);
  }
});

test("sign in and open a problem with the keyboard alone", async ({ page }) => {
  await page.goto("/login");
  const email = page.getByPlaceholder("you@example.com");
  await email.focus();
  await page.keyboard.type(PLAYER.email);
  await page.keyboard.press("Tab");
  await expect(page.getByPlaceholder("Enter your password")).toBeFocused();
  await page.keyboard.type(PLAYER.password);
  await page.keyboard.press("Enter");
  await expect(page).not.toHaveURL(/\/login/);
  const link = page.getByRole("link", { name: "Pair sum", exact: true });
  await expect(link).toBeVisible();
  // Tab through the page until the problem link takes focus, then follow it.
  for (let i = 0; i < 60 && !(await link.evaluate(el => el === document.activeElement)); i++) await page.keyboard.press("Tab");
  await expect(link).toBeFocused();
  await page.keyboard.press("Enter");
  await expect(page.getByRole("heading", { name: "Pair sum", level: 1 })).toBeVisible();
});

test.describe("on a small screen", () => {
  test.use({ viewport: { width: 375, height: 740 } });

  test("the catalog and problem page fit without sideways scrolling", async ({ page }) => {
    const fits = () => page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth + 1);
    await signIn(page);
    await expect(page.getByRole("link", { name: "Pair sum", exact: true })).toBeVisible();
    expect(await fits(), "catalog is wider than the screen").toBe(true);
    await page.getByRole("link", { name: "Pair sum", exact: true }).click();
    await expect(page.getByRole("heading", { name: "Pair sum", level: 1 })).toBeVisible();
    expect(await fits(), "problem page is wider than the screen").toBe(true);
    await expect(page.getByRole("button", { name: "Submit", exact: true })).toBeInViewport();
  });
});
