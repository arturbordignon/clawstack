import { expect, test } from "@playwright/test";

import { ensureScriptedProvider, signIn } from "./helpers";

const screenshots = process.env.CLAWSTACK_SCREENSHOTS === "1";

test("connect an AI app over MCP with a generated token", async ({ page }) => {
  await signIn(page);
  await ensureScriptedProvider(page);
  const providers = (await (await page.request.get("/api/v1/providers")).json()) as {
    id: string;
    kind: string;
  }[];
  await page.request.post("/api/v1/agents", {
    headers: { "X-Clawstack-Client": "web" },
    data: {
      name: "Desk helper",
      provider_id: providers.find((p) => p.kind === "scripted")?.id,
      model: "scripted-echo",
    },
  });

  await page.getByRole("link", { name: "Settings" }).click();
  await page.getByRole("tab", { name: "AI apps" }).click();
  await expect(page.getByText("cs_your_token")).toBeVisible();
  if (screenshots) await page.screenshot({ path: "../../docs/images/connect-ai-apps.png" });
  await page.getByRole("button", { name: "Create token" }).click();
  await expect(page.getByText(/Token created/)).toBeVisible();
  const command = await page.locator("pre").first().textContent();
  const token = command?.match(/Bearer (cs_[\w-]+)/)?.[1];
  expect(token).toBeTruthy();
  expect(command).toContain("claude mcp add --transport http clawstack");

  // What Claude Code or Codex would send, using only the token.
  const rpc = (body: object) =>
    page.request.post("/mcp", {
      headers: { Authorization: `Bearer ${token}`, Cookie: "" },
      data: { jsonrpc: "2.0", id: 1, ...body },
    });
  const init = await (
    await rpc({ method: "initialize", params: { protocolVersion: "2025-06-18" } })
  ).json();
  expect(init.result.serverInfo.name).toBe("clawstack");
  const called = await (
    await rpc({
      method: "tools/call",
      params: {
        name: "run_agent",
        arguments: { agent: "Desk helper", input: "hello from my app" },
      },
    })
  ).json();
  expect(called.result.structuredContent.output).toBe("Echo: hello from my app");

  await page.getByRole("link", { name: "Executions" }).click();
  await expect(page.getByText("Started from a connected AI app").first()).toBeVisible();
});
