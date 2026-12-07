import { expect, test } from "@playwright/test";

import { ensureScriptedProvider, signIn } from "./helpers";

test("create a webhook schedule and trigger it from outside", async ({ page }) => {
  await signIn(page);
  await ensureScriptedProvider(page);
  const headers = { "X-Clawstack-Client": "web" };
  const providers = (await (await page.request.get("/api/v1/providers")).json()) as {
    id: string;
    kind: string;
  }[];
  const scripted = providers.find((p) => p.kind === "scripted");
  const agentResponse = await page.request.post("/api/v1/agents", {
    headers,
    data: { name: "Triage bot", provider_id: scripted?.id, model: "scripted-echo" },
  });
  expect(agentResponse.ok()).toBe(true);

  await page.getByRole("link", { name: "Schedules" }).click();
  await expect(page.getByRole("heading", { name: "Schedules" })).toBeVisible();
  await page.getByRole("button", { name: "New schedule" }).click();
  const dialog = page.getByRole("dialog");
  await dialog.getByLabel("Name").fill("New issue triage");
  await dialog.getByLabel("Agent").selectOption({ label: "Triage bot" });
  await dialog.getByLabel("Message").fill("Triage the new issue.");
  await dialog.getByLabel("When").selectOption("webhook");
  await dialog.getByRole("button", { name: "Create schedule" }).click();

  const urlDialog = page.getByRole("dialog", { name: "Copy the webhook URL" });
  const url = await urlDialog.getByRole("textbox").inputValue();
  expect(url).toContain("/api/v1/hooks/cs_");
  await urlDialog.getByRole("button", { name: "Close" }).click();

  // Called like an external system would: no session cookie, only the secret URL.
  const call = await page.request.fetch(url, {
    method: "POST",
    data: { issue: 123, title: "Login fails" },
    headers: { Cookie: "" },
  });
  expect(call.status()).toBe(202);

  const row = page.getByRole("listitem").filter({ hasText: "New issue triage" });
  await row.getByRole("link", { name: "Runs" }).click();
  await expect(page.getByText("Showing runs of one schedule.")).toBeVisible();
  await expect(page.getByText("Started by a webhook call to New issue triage")).toBeVisible();
  await expect(page.getByRole("link", { name: /Triage the new issue/ })).toBeVisible();
});
