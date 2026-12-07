import { expect, test, type Page } from "@playwright/test";

import { ensureScriptedProvider, signIn } from "./helpers";

const screenshots = process.env.CLAWSTACK_SCREENSHOTS === "1";
const FIXTURE = "../api/tests/fixtures/knowledge/leave-policy.md";

test("build a collection, search it and let an agent cite it", async ({ page }) => {
  await signIn(page);
  await ensureScriptedProvider(page);

  await page.getByRole("link", { name: "Knowledge" }).click();
  await expect(page.getByRole("heading", { name: "Knowledge" })).toBeVisible();
  await page.getByRole("button", { name: "New collection" }).first().click();
  const dialog = page.getByRole("dialog");
  await dialog.getByLabel("Name", { exact: true }).fill("Company handbook");
  await dialog.getByLabel("Embedding provider").selectOption({ label: "scripted" });
  await dialog.getByLabel("Embedding model").fill("scripted-embed");
  await dialog.getByLabel("Chunking").selectOption("markdown");
  await dialog.getByRole("button", { name: "Create collection" }).click();
  await expect(page.getByRole("heading", { name: "Company handbook" })).toBeVisible();

  await page.getByLabel("Choose files to upload").setInputFiles(FIXTURE);
  const row = page.getByRole("row").filter({ hasText: "leave-policy.md" });
  await expect(row.getByText("ready", { exact: true })).toBeVisible({ timeout: 15_000 });
  await shot(page, "knowledge-documents");

  await page.getByRole("tab", { name: "Search" }).click();
  await page.getByLabel("Search query").fill("how many days of paid annual leave");
  await page.getByRole("button", { name: "Search", exact: true }).click();
  await expect(page.getByText(/24 days of paid annual leave/).first()).toBeVisible();

  await page.getByRole("link", { name: "Agents" }).click();
  await expect(page.getByRole("heading", { name: "Agents" })).toBeVisible();
  await page.getByRole("button", { name: "New agent" }).first().click();
  const create = page.getByRole("dialog");
  await create.getByLabel("Name").fill("Handbook assistant");
  await create.getByLabel("Provider").selectOption({ label: "scripted (scripted)" });
  const model = create.getByRole("combobox", { name: "Model" });
  await expect(model).toBeEnabled();
  await model.selectOption("scripted-echo");
  await create.getByRole("button", { name: "Create agent" }).click();
  await expect(page.getByRole("heading", { name: /Handbook assistant/ })).toBeVisible();

  const tool = page.getByRole("listitem").filter({ hasText: "Search the documents" });
  await tool.getByRole("checkbox").first().check();
  await tool.getByRole("checkbox", { name: /Company handbook/ }).check();
  await page.getByRole("button", { name: "Save changes" }).click();
  await expect(page.getByRole("status").filter({ hasText: /^Saved$/ })).toBeVisible();

  await page.getByRole("button", { name: "Chat" }).click();
  const message = page.getByLabel("Message");
  await message.fill('/tool knowledge_search {"query": "sick leave doctor note"}');
  await message.press("Enter");
  await expect(page.getByText(/Tool knowledge_search returned/)).toBeVisible();
  await expect(page.getByText(/answer cites none of the \d+ retrieved passages/)).toBeVisible();
});

async function shot(page: Page, name: string) {
  if (screenshots) await page.screenshot({ path: `../../docs/images/${name}.png` });
}
