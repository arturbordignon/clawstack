import { expect, type Page } from "@playwright/test";

export async function signIn(page: Page) {
  // The login page sends a fresh instance on to setup.
  await page.goto("/login");
  const heading = page.getByRole("heading", { name: /^(Sign in|Create the administrator)$/ });
  await expect(heading).toBeVisible();
  if ((await heading.textContent()) === "Create the administrator") {
    await page.getByLabel("Name").fill("Ada Admin");
    await page.getByLabel("Email").fill("ada@example.com");
    await page.getByLabel("Password").fill("a-long-password");
    await page.getByRole("button", { name: "Create account" }).click();
  } else {
    await page.getByLabel("Email").fill("ada@example.com");
    await page.getByLabel("Password").fill("a-long-password");
    await page.getByRole("button", { name: "Sign in" }).click();
  }
  await expect(page.getByRole("heading", { name: /Hello/ })).toBeVisible();
}

export async function ensureScriptedProvider(page: Page) {
  const headers = { "X-Clawstack-Client": "web" };
  const providers = (await (await page.request.get("/api/v1/providers")).json()) as {
    kind: string;
  }[];
  if (!providers.some((p) => p.kind === "scripted")) {
    const response = await page.request.post("/api/v1/providers", {
      headers,
      data: { name: "scripted", kind: "scripted" },
    });
    expect(response.ok()).toBe(true);
  }
}
