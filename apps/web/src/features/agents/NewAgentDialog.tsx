import { useState, type FormEvent } from "react";
import { useNavigate } from "react-router";

import { Button } from "@/components/ui/button";
import { Dialog } from "@/components/ui/dialog";
import { Field, Input } from "@/components/ui/field";
import { ErrorNote } from "@/components/ui/page";
import { cn } from "@/lib/utils";

import { useAgentMutations, useTemplates } from "./api";
import { ModelPicker } from "./ModelPicker";

export function NewAgentDialog({
  open,
  onOpenChange,
}: {
  open: boolean;
  onOpenChange: (open: boolean) => void;
}) {
  const templates = useTemplates();
  const { create, fromTemplate } = useAgentMutations();
  const navigate = useNavigate();
  const [templateId, setTemplateId] = useState<string>("");
  const [name, setName] = useState("");
  const [target, setTarget] = useState({ providerId: "", model: "" });
  const mutation = templateId ? fromTemplate : create;

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    const agent = templateId
      ? await fromTemplate.mutateAsync({
          template_id: templateId,
          provider_id: target.providerId,
          model: target.model,
          name: name || undefined,
        })
      : await create.mutateAsync({ name, provider_id: target.providerId, model: target.model });
    onOpenChange(false);
    void navigate(`/agents/${agent.id}`);
  };

  const choices = [
    {
      id: "",
      name: "Blank agent",
      summary: "Start with no tools and write your own instructions.",
    },
    ...(templates.data ?? []),
  ];

  return (
    <Dialog
      open={open}
      onOpenChange={onOpenChange}
      title="New agent"
      wide
      description="Pick a starting point. You can change everything afterwards."
    >
      <form onSubmit={(e) => void submit(e).catch(() => undefined)} className="grid gap-5">
        <fieldset className="grid gap-2">
          <legend className="mb-2 text-sm font-medium">Starting point</legend>
          {choices.map((choice) => (
            <label
              key={choice.id || "blank"}
              className={cn(
                "flex cursor-pointer gap-3 rounded-control border px-3.5 py-3 text-sm",
                templateId === choice.id
                  ? "border-signal bg-signal-soft"
                  : "border-rule hover:bg-sunken",
              )}
            >
              <input
                type="radio"
                name="template"
                className="mt-1 accent-[var(--color-signal)]"
                checked={templateId === choice.id}
                onChange={() => setTemplateId(choice.id)}
              />
              <span>
                <span className="block font-medium">{choice.name}</span>
                <span className="block text-muted">{choice.summary}</span>
              </span>
            </label>
          ))}
        </fieldset>
        <Field label="Name" hint={templateId ? "Leave empty to use the template name." : undefined}>
          {(id) => (
            <Input
              id={id}
              value={name}
              required={!templateId}
              maxLength={120}
              onChange={(e) => setName(e.target.value)}
            />
          )}
        </Field>
        <ModelPicker providerId={target.providerId} model={target.model} onChange={setTarget} />
        <ErrorNote error={mutation.error} />
        <div className="flex justify-end gap-2">
          <Button onClick={() => onOpenChange(false)}>Cancel</Button>
          <Button
            type="submit"
            variant="primary"
            disabled={mutation.isPending || !target.providerId || !target.model}
          >
            Create agent
          </Button>
        </div>
      </form>
    </Dialog>
  );
}
