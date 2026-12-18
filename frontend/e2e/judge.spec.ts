import { expect, test, type APIRequestContext, type Page } from "@playwright/test";

// Accounts created by backend/e2e_stack.py inside its throwaway database.
const ADMIN = { email: "admin@e2e.test", password: "E2e-admin-pass1" };
const PLAYER = { email: "player@e2e.test", password: "E2e-player-pass1" };
const PAIR_SUM = "class Solution:\n    def pairSum(self, a: int, b: int) -> int:\n        return a + b\n";
const RISE = "class Solution:\n    def largestRise(self, prices):\n        low, best = prices[0], 0\n        for p in prices:\n            low = min(low, p)\n            best = max(best, p - low)\n        return best\n";
const WRONG ="class Solution:\n    def pairSum(self, a: int, b: int) -> int:\n        return a - b\n";

async function signIn(page: Page, who = PLAYER) {
  await page.goto("/login");
  await page.getByPlaceholder("you@example.com").fill(who.email);
  await page.getByPlaceholder("Enter your password").fill(who.password);
  await page.getByRole("button", { name: /Sign in/ }).click();
  // The app returns to the page that required sign-in, or the catalog.
  await expect(page).not.toHaveURL(/\/login/);
}

async function setCode(page: Page, code: string) {
  await expect(page.locator(".monaco-editor").first()).toBeVisible();
  // Typing into Monaco triggers auto-indent and bracket completion; set the model directly.
  await page.waitForFunction(() => (window as any).monaco?.editor.getModels().length > 0);
  await page.evaluate(value => (window as any).monaco.editor.getModels().at(-1).setValue(value), code);
}

async function adminApi(request: APIRequestContext) {
  const login = await request.post("/api/auth/login", { form: { username: ADMIN.email, password: ADMIN.password } });
  const headers = { Authorization: "Bearer " + (await login.json()).access_token };
  const problems: { id: string; title: string }[] = await (await request.get("/api/admin/problems/", { headers })).json();
  const id = (title: string) => problems.find(p => p.title === title)!.id;
  const schedule = async (title: string, mode: string, startIn: number, endIn: number, problem: string) => {
    const now = Date.now();
    const response = await request.post("/api/contests", { headers, data: {
      title, mode, problems: [id(problem)],
      start: new Date(now + startIn * 1000).toISOString(), end: new Date(now + endIn * 1000).toISOString() } });
    expect(response.status(), await response.text()).toBe(201);
    return (await response.json()).id as string;
  };
  return { id, schedule };
}

test("a player signs in and sees the catalog", async ({ page }) => {
  await signIn(page);
  await expect(page.getByText("Pair sum").first()).toBeVisible();
  await expect(page.getByText("Largest rise").first()).toBeVisible();
});

test("recommendations give reasons and the coach reports an outage", async ({ page }) => {
  await signIn(page);
  const picks = page.locator(".picks");
  await expect(picks.getByRole("heading", { name: /Recommended for you/ })).toBeVisible();
  await expect(picks.locator("p").first()).toHaveText(/\.$/);
  await expect(picks).not.toContainText("%");
  await picks.getByRole("link").first().click();
  await expect(page).toHaveURL(/\/problems\//);
  // The browser stack has no AI key: the coach must say so, not pretend it is a hint.
  await page.getByRole("button", { name: "Coach" }).click();
  await page.getByRole("button", { name: "Hint 1/3" }).click();
  await expect(page.getByRole("alert").filter({ hasText: "Coach unavailable" }))
    .toContainText("The AI coach is not configured on this server.");
  await expect(page.getByRole("button", { name: "Hint 1/3" })).toBeVisible();
});

test("run the examples, then submit right and wrong answers", async ({ page }) => {
  await signIn(page);
  await page.getByRole("link", { name: "Pair sum", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Pair sum", level: 1 })).toBeVisible();
  await expect(page).toHaveURL(/\/problems\//);
  await setCode(page, PAIR_SUM);
  await page.getByRole("button", { name: "Run" }).click();
  await expect(page.getByText(/2\/2 passed/)).toBeVisible({ timeout: 60_000 });
  await page.getByRole("button", { name: "Submit", exact: true }).click();
  await expect(page.getByText(/4\/4 passed/)).toBeVisible({ timeout: 60_000 });
  await expect(page.getByText("Hidden test").first()).toBeVisible();
  // Solving unlocks the editorial section and the runtime comparison.
  await page.getByRole("button", { name: "Insights" }).click();
  await expect(page.getByRole("heading", { name: "Editorial" })).toBeVisible();
  await expect(page.getByText(/Your fastest python solution takes \d+ ms/)).toBeVisible();
  await page.getByRole("button", { name: "Console" }).click();
  await setCode(page, WRONG);
  await page.getByRole("button", { name: "Submit", exact: true }).click();
  await expect(page.getByRole("heading", { name: /Wrong Answer/ })).toBeVisible({ timeout: 60_000 });
});

test("an interview round survives a reload", async ({ page }) => {
  await signIn(page);
  await page.getByRole("link", { name: "Count the vowels", exact: true }).click();
  await page.getByRole("button", { name: "Interview" }).click();
  await page.getByLabel("Interview duration").selectOption("45");
  await page.getByRole("button", { name: "Start interview" }).click();
  const plan = page.getByLabel("1. Explain your approach and expected complexity");
  await plan.fill("Scan the word once and count vowels in a set: O(n) time, O(1) space.");
  await expect(page.getByRole("status").filter({ hasText: "Saved" })).toBeVisible();
  await page.reload();
  await page.getByRole("button", { name: "Interview" }).click();
  await expect(plan).toHaveValue(/Scan the word once/);
  await expect(page.getByText(/^4[45]:\d\d$/)).toBeVisible();
  await page.getByRole("button", { name: "Reset round" }).click();
  await expect(page.getByRole("button", { name: "Start interview" })).toBeVisible();
});

test("drafts are saved on the device and survive a reload", async ({ page }) => {
  await signIn(page);
  await page.getByRole("link", { name: "Largest rise", exact: true }).click();
  const draft = "class Solution:\n    def largestRise(self, prices):\n        return 0  # draft\n";
  await setCode(page, draft);
  await expect(page.getByText("Saved on this device")).toBeVisible();
  await page.reload();
  await page.waitForFunction(() => (window as any).monaco?.editor.getModels().length > 0);
  expect(await page.evaluate(() => (window as any).monaco.editor.getModels().at(-1).getValue())).toBe(draft);
});

test("contest standings update live without a reload", async ({ page, browser, request }, testInfo) => {
  test.setTimeout(120_000);
  const admin = await adminApi(request);
  const title = "E2E live " + Date.now();
  await admin.schedule(title, "practice", -30, 900, "Largest rise");
  // The admin watches the standings in one session...
  await signIn(page, ADMIN);
  await page.getByRole("link", { name: "Contests" }).click();
  await page.getByRole("button", { name: new RegExp(title) }).click();
  await expect(page.getByText("Provisional · updates live")).toBeVisible();
  await expect(page.getByRole("cell", { name: "e2e-player" })).toHaveCount(0);
  // ...while the player solves the problem in another.
  const context = await browser.newContext({ baseURL: testInfo.project.use.baseURL });
  const player = await context.newPage();
  await signIn(player);
  await player.getByRole("link", { name: "Contests" }).click();
  await player.getByRole("button", { name: new RegExp(title) }).click();
  await player.getByRole("link", { name: /Largest rise/ }).click();
  await setCode(player, RISE);
  await player.getByRole("button", { name: "Submit to contest" }).click();
  await expect(player.getByText(/4\/4 passed/)).toBeVisible({ timeout: 60_000 });
  await context.close();
  await expect(page.getByRole("cell", { name: "e2e-player" })).toBeVisible({ timeout: 20_000 });
});

test("a practice contest runs from entry to final standings", async ({ page, request }) => {
  test.setTimeout(150_000);
  const admin = await adminApi(request);
  const title = "E2E practice " + Date.now();
  await admin.schedule(title, "practice", -30, 50, "Pair sum");
  await signIn(page);
  await page.getByRole("link", { name: "Contests" }).click();
  await page.getByRole("button", { name: new RegExp(title) }).click();
  await expect(page.getByText("Practice · unrated")).toBeVisible();
  await page.getByRole("link", { name: /Pair sum/ }).click();
  await expect(page).toHaveURL(/\?contest=/);
  await setCode(page, PAIR_SUM);
  await page.getByRole("button", { name: "Submit to contest" }).click();
  await expect(page.getByText(/4\/4 passed/)).toBeVisible({ timeout: 60_000 });
  await page.getByRole("link", { name: /Contests/ }).first().click();
  await page.getByRole("button", { name: new RegExp(title) }).click();
  await expect(page.getByRole("cell", { name: "e2e-player" })).toBeVisible();
  // The dispatcher finalizes once the contest ends and every judgment has landed.
  await expect(async () => {
    await page.reload();
    await page.getByRole("button", { name: new RegExp(title) }).click();
    await expect(page.getByText("Final results")).toBeVisible({ timeout: 3_000 });
  }).toPass({ timeout: 100_000, intervals: [5_000] });
});

test("rated contests hide the problem beforehand and turn off assistance", async ({ page, request }) => {
  test.setTimeout(120_000);
  const admin = await adminApi(request);
  const problem = admin.id("Count the vowels");
  const title = "E2E rated " + Date.now();
  await admin.schedule(title, "rated", 15, 300, "Count the vowels");
  await signIn(page);
  await page.goto("/problems/" + problem);
  await expect(page.getByRole("alert")).toContainText("Problem unavailable");
  await expect(async () => {
    await page.goto("/contests");
    await page.getByRole("button", { name: new RegExp(title) }).click();
    await page.getByRole("link", { name: /Count the vowels/ }).click({ timeout: 2_000 });
  }).toPass({ timeout: 60_000, intervals: [3_000] });
  await expect(page.getByText(/AI coach and discussion are off/)).toBeVisible();
  await expect(page.getByRole("button", { name: "Coach" })).toHaveCount(0);
  await expect(page.getByRole("button", { name: "Discuss" })).toHaveCount(0);
  await expect(page.getByRole("button", { name: "Console" })).toBeVisible();
});

test("an expired session returns to the sign-in page", async ({ page }) => {
  await signIn(page);
  // Let the post-sign-in navigation finish, or the next goto can be aborted by it.
  await expect(page.getByText("Pair sum").first()).toBeVisible();
  await page.evaluate(() => localStorage.setItem("token", "expired.invalid.token"));
  await page.goto("/");
  await expect(page).toHaveURL(/\/login\?expired=1/);
  await expect(page.getByText("Your session expired")).toBeVisible();
});

test("only admins reach the admin console", async ({ page }) => {
  await signIn(page);
  await page.goto("/admin");
  await expect(page).toHaveURL(/\/$/);
  await expect(page.getByText("Keep as draft")).toHaveCount(0);
  await signIn(page, ADMIN);
  await page.goto("/admin");
  await expect(page.getByText("Keep as draft")).toBeVisible();
});
