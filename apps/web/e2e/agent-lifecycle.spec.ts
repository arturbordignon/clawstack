import { expect, test, type Page } from "@playwright/test";

/**
 * Drives the whole product the way a new user would, against a real API server
 * and database. The scripted provider stands in for a model so the run is
 * deterministic; every other part (auth, worker, tools, approvals, SSE) is real.
 */

const screenshots = process.env.CLAWSTACK_SCREENSHOTS === "1";

async function shot(page: Page, name: string) {
  if (screenshots) {
    await page.screenshot({ path: `../../docs/images/${name}.png` });
  }
}

test.describe.configure({ mode: "serial" });

test("set up, create an agent, chat, approve and inspect the trace", async ({ page }) => {
  await page.goto("/");
  await expect(page).toHaveURL(/\/setup$/);
  await page.getByLabel("Name").fill("Ada Admin");
  await page.getByLabel("Email").fill("ada@example.com");
  await page.getByLabel("Password").fill("a-long-password");
  await page.getByRole("button", { name: "Create account" }).click();
  await expect(page.getByRole("heading", { name: "Hello, Ada Admin" })).toBeVisible();
  await expect(page.getByText("Connect a model provider")).toBeVisible();

  await page.getByRole("link", { name: "Settings" }).click();
  await expect(page.getByRole("heading", { name: "Settings" })).toBeVisible();
  await page.getByRole("button", { name: "Add provider" }).first().click();
  const dialog = page.getByRole("dialog");
  await dialog.getByLabel("Type").selectOption("scripted");
  await dialog.getByRole("button", { name: "Add provider" }).click();
  await expect(page.getByText("scripted://local")).toBeVisible();
  await page.getByRole("button", { name: "Check connection" }).click();
  await expect(page.getByText(/Reachable/)).toBeVisible();

  await page.getByRole("link", { name: "Agents" }).click();
  await expect(page.getByRole("heading", { name: "Agents" })).toBeVisible();
  await page.getByRole("button", { name: "New agent" }).first().click();
  const create = page.getByRole("dialog");
  await create.getByText("Workspace editor").click();
  await create.getByLabel("Provider").selectOption({ label: "scripted (scripted)" });
  const model = create.getByRole("combobox", { name: "Model" });
  await expect(model).toBeEnabled();
  await model.selectOption("scripted-echo");
  await create.getByRole("button", { name: "Create agent" }).click();
  await expect(page.getByRole("heading", { name: /Workspace editor/ })).toBeVisible();

  // Enable the calculator as well, then save.
  const calculator = page
    .getByRole("listitem")
    .filter({ hasText: "Evaluate an arithmetic expression" });
  await calculator.getByRole("checkbox").check();
  await page.getByRole("button", { name: "Save changes" }).click();
  await expect(page.getByRole("status").filter({ hasText: /^Saved$/ })).toBeVisible();
  await shot(page, "agent-editor");

  await page.getByRole("button", { name: "Chat" }).click();
  const message = page.getByLabel("Message");
  await message.fill('/tool calculator {"expression": "17 * 23"}');
  await message.press("Enter");
  await expect(page.getByText('Tool calculator returned: {"result": 391}')).toBeVisible();

  await message.fill('/tool file_write {"path": "notes/plan.md", "content": "Ship it"}');
  await message.press("Enter");
  const approval = page.getByRole("region", { name: "Approval for file_write" });
  await expect(approval).toBeVisible();
  await expect(page.getByRole("link", { name: "Approvals" })).toContainText("1");
  await shot(page, "chat-approval");
  await approval.getByRole("button", { name: "Approve" }).click();
  await expect(page.getByText(/Tool file_write returned: .*notes\/plan\.md/)).toBeVisible();

  await page.getByRole("link", { name: "Trace", exact: true }).click();
  await expect(page.getByRole("heading", { name: /Execution/ })).toBeVisible();
  await expect(page.getByText("Succeeded", { exact: true })).toBeVisible();
  const trace = page.getByRole("table", { name: "Execution trace" });
  await expect(trace.getByText("Approval for file_write")).toBeVisible();
  await expect(trace.getByText("approved", { exact: true })).toBeVisible();
  await trace.getByRole("button", { name: /Model call 1/ }).click();
  await expect(trace.getByText(/input tokens/)).toBeVisible();
  await shot(page, "execution-trace");

  await page.getByRole("link", { name: "Executions" }).click();
  await expect(page.getByRole("link", { name: /tool file_write/ })).toBeVisible();
  await shot(page, "executions");
});

test("a member cannot see another user's agents and cannot manage providers", async ({ page }) => {
  await page.goto("/login");
  await page.getByLabel("Email").fill("ada@example.com");
  await page.getByLabel("Password").fill("a-long-password");
  await page.getByRole("button", { name: "Sign in" }).click();
  await page.getByRole("link", { name: "Settings" }).click();
  await page.getByRole("tab", { name: "Users" }).click();
  await page.getByRole("button", { name: "Add user" }).click();
  const dialog = page.getByRole("dialog");
  await dialog.getByLabel("Name").fill("Bo Member");
  await dialog.getByLabel("Email").fill("bo@example.com");
  await dialog.getByLabel("Initial password").fill("another-long-password");
  await dialog.getByRole("button", { name: "Add user" }).click();
  await expect(page.getByText("bo@example.com")).toBeVisible();
  await page.getByRole("button", { name: "Sign out" }).click();

  await page.getByLabel("Email").fill("bo@example.com");
  await page.getByLabel("Password").fill("another-long-password");
  await page.getByRole("button", { name: "Sign in" }).click();
  await page.getByRole("link", { name: "Agents" }).click();
  await expect(page.getByText("No agents yet")).toBeVisible();
  await page.getByRole("link", { name: "Settings" }).click();
  await expect(page.getByText("Only administrators can change them.")).toBeVisible();
  await expect(page.getByRole("button", { name: "Add provider" })).toHaveCount(0);
});
