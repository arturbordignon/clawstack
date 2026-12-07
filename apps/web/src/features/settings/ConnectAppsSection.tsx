import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Check, Copy, KeyRound } from "lucide-react";
import { useState } from "react";

import { Button } from "@/components/ui/button";
import { Code, ErrorNote, Panel } from "@/components/ui/page";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { post } from "@/lib/api/client";
import type { ApiTokenCreated } from "@/lib/api/types";

const TOKEN_PLACEHOLDER = "cs_your_token";

const TOOLS = [
  ["list_agents, run_agent, get_run", "Hand tasks to your CLAWSTACK agents and get their answers."],
  ["list_collections, search_knowledge", "Search your knowledge collections, with refs to cite."],
  ["search_memory, save_memory", "Read and add to the memory your agents share."],
];

function CopyBlock({ value }: { value: string }) {
  const [copied, setCopied] = useState(false);
  return (
    <div className="relative">
      <Code value={value} className="pr-12" />
      <Button
        size="icon"
        variant="ghost"
        className="absolute top-1.5 right-1.5"
        aria-label="Copy"
        onClick={() => {
          void navigator.clipboard.writeText(value);
          setCopied(true);
          window.setTimeout(() => setCopied(false), 1500);
        }}
      >
        {copied ? <Check /> : <Copy />}
      </Button>
    </div>
  );
}

export function ConnectAppsSection() {
  const queryClient = useQueryClient();
  const [token, setToken] = useState<string | null>(null);
  const create = useMutation({
    mutationFn: () =>
      post<ApiTokenCreated>("/auth/tokens", { name: "AI app (MCP)", expires_in_days: 365 }),
    onSuccess: (created) => {
      setToken(created.token);
      void queryClient.invalidateQueries({ queryKey: ["tokens"] });
    },
  });
  const url = `${window.location.origin}/mcp`;
  const shown = token ?? TOKEN_PLACEHOLDER;
  const local = ["localhost", "127.0.0.1"].includes(window.location.hostname);

  return (
    <div className="grid max-w-3xl gap-6">
      <div>
        <h2 className="font-semibold">Use CLAWSTACK from Claude or ChatGPT apps</h2>
        <p className="mt-1 text-sm text-muted">
          Connect your own Claude or Codex app to CLAWSTACK as an MCP server. You keep chatting in
          that app on your own plan, and it can use your CLAWSTACK agents, knowledge and memory.
          CLAWSTACK never sees your Claude or ChatGPT login.
        </p>
      </div>

      <Panel className="px-5 py-4">
        <ul className="grid gap-2 text-sm">
          {TOOLS.map(([names, text]) => (
            <li key={names}>
              <span className="font-mono text-[13px]">{names}</span>
              <span className="text-muted">: {text}</span>
            </li>
          ))}
        </ul>
        <p className="mt-3 text-xs text-muted">
          Approvals are not available to connected apps: tool calls that need your approval still
          wait for you in Approvals.
        </p>
      </Panel>

      <section className="grid gap-3">
        <h3 className="text-sm font-medium">1. Create a token for the app</h3>
        {token ? (
          <p className="text-sm text-ok" role="status">
            Token created. It is filled into the instructions below and shown only now; copy it
            before leaving this page.
          </p>
        ) : (
          <div className="flex items-center gap-3">
            <Button variant="primary" onClick={() => create.mutate()} disabled={create.isPending}>
              <KeyRound /> Create token
            </Button>
            <span className="text-sm text-muted">Valid for a year. Revoke it in API tokens.</span>
          </div>
        )}
        <ErrorNote error={create.error} />
      </section>

      <section className="grid gap-3">
        <h3 className="text-sm font-medium">2. Add CLAWSTACK to your app</h3>
        <p className="text-sm text-muted">
          Server URL: <span className="font-mono text-[13px] text-ink">{url}</span>
        </p>
        <Tabs defaultValue="claude-code">
          <TabsList>
            <TabsTrigger value="claude-code">Claude Code</TabsTrigger>
            <TabsTrigger value="claude-app">Claude Desktop and claude.ai</TabsTrigger>
            <TabsTrigger value="codex">Codex</TabsTrigger>
            <TabsTrigger value="other">Other MCP clients</TabsTrigger>
          </TabsList>
          <TabsContent value="claude-code" className="grid gap-2 pt-4">
            <p className="text-sm text-muted">Run this in a terminal:</p>
            <CopyBlock
              value={`claude mcp add --transport http clawstack ${url} \\\n  --header "Authorization: Bearer ${shown}"`}
            />
          </TabsContent>
          <TabsContent value="claude-app" className="grid gap-2 pt-4 text-sm text-muted">
            <p>
              Add a custom connector with the server URL above. Under Sign-in method choose "API
              key", paste the token, and send it as "Authorization: Bearer". See{" "}
              <a
                className="text-signal hover:underline"
                href="https://support.claude.com/en/articles/11175166-getting-started-with-custom-connectors-using-remote-mcp"
                target="_blank"
                rel="noreferrer"
              >
                Anthropic's guide to custom connectors
              </a>
              .
            </p>
            {local ? (
              <p className="text-run">
                Claude connects to custom connectors from Anthropic's servers, so this address (
                {window.location.host}) will not work. Serve CLAWSTACK at a public HTTPS address on
                port 443 first. Claude Code and Codex on this computer can use it as is.
              </p>
            ) : null}
          </TabsContent>
          <TabsContent value="codex" className="grid gap-2 pt-4">
            <p className="text-sm text-muted">Add this to ~/.codex/config.toml:</p>
            <CopyBlock
              value={`[mcp_servers.clawstack]\nurl = "${url}"\nbearer_token_env_var = "CLAWSTACK_TOKEN"`}
            />
            <p className="text-sm text-muted">
              Then set the token in your shell before starting Codex:
            </p>
            <CopyBlock value={`export CLAWSTACK_TOKEN="${shown}"`} />
          </TabsContent>
          <TabsContent value="other" className="pt-4 text-sm text-muted">
            Any client that supports remote MCP servers over Streamable HTTP works: use the server
            URL and send the token in an{" "}
            <span className="font-mono text-[13px]">Authorization: Bearer</span> header.
          </TabsContent>
        </Tabs>
      </section>
    </div>
  );
}
