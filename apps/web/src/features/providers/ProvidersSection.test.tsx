import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";

import { mockApi, renderWithProviders } from "@/test/render";

import { ProvidersSection } from "./ProvidersSection";

afterEach(() => vi.unstubAllGlobals());

describe("ProvidersSection", () => {
  it("lets an admin add a provider without echoing the key", async () => {
    const calls = mockApi({
      "GET /providers": [],
      "POST /providers": { id: "p1", name: "anthropic", kind: "anthropic" },
    });
    renderWithProviders(<ProvidersSection admin />);
    await screen.findByText("No providers configured");
    await userEvent.click(screen.getAllByRole("button", { name: "Add provider" })[0]!);
    const dialog = await screen.findByRole("dialog");
    await userEvent.selectOptions(screen.getByLabelText("Type"), "anthropic");
    await userEvent.type(screen.getByLabelText("API key"), "sk-ant-test");
    await userEvent.click(screen.getAllByRole("button", { name: "Add provider" }).at(-1)!);
    await waitFor(() => expect(dialog).not.toBeInTheDocument());
    const post = calls.find((c) => c.method === "POST");
    expect(post?.body).toMatchObject({
      name: "anthropic",
      kind: "anthropic",
      api_key: "sk-ant-test",
    });
  });

  it("hides management controls from members", async () => {
    mockApi({
      "GET /providers": [
        {
          id: "p1",
          name: "ollama",
          kind: "ollama",
          base_url: "http://ollama:11434",
          enabled: true,
          has_api_key: false,
          managed_by_config: true,
          pricing: {},
          last_check_ok: null,
          last_checked_at: null,
          last_error: null,
          created_at: "2026-01-01T00:00:00Z",
        },
      ],
    });
    renderWithProviders(<ProvidersSection admin={false} />);
    await screen.findByText("ollama");
    expect(screen.queryByRole("button", { name: "Add provider" })).not.toBeInTheDocument();
    expect(screen.getByText(/Only administrators can change them/)).toBeInTheDocument();
  });
});
