import { Field, Input, Select } from "@/components/ui/field";
import { useModels, useProviders } from "@/features/providers/api";

interface Props {
  providerId: string;
  model: string;
  onChange: (value: { providerId: string; model: string }) => void;
}

/** Provider and model selection. Falls back to free text when the provider
 * cannot list its models (offline, or an endpoint without /models). */
export function ModelPicker({ providerId, model, onChange }: Props) {
  const providers = useProviders();
  const models = useModels(providerId || null);
  const enabled = providers.data?.filter((p) => p.enabled) ?? [];

  return (
    <div className="grid gap-4 sm:grid-cols-2">
      <Field
        label="Provider"
        hint={
          enabled.length
            ? undefined
            : "No enabled providers. An administrator adds them in Settings."
        }
      >
        {(id) => (
          <Select
            id={id}
            value={providerId}
            required
            onChange={(e) => onChange({ providerId: e.target.value, model: "" })}
          >
            <option value="" disabled>
              Choose a provider
            </option>
            {enabled.map((p) => (
              <option key={p.id} value={p.id}>
                {p.name} ({p.kind.replace("_", " ")})
              </option>
            ))}
          </Select>
        )}
      </Field>
      <Field
        label="Model"
        hint={models.error ? "Could not list models; type the model name." : undefined}
      >
        {(id) =>
          providerId && models.isPending ? (
            <Select id={id} disabled value="">
              <option value="">Loading models</option>
            </Select>
          ) : models.data?.length ? (
            <Select
              id={id}
              value={model}
              required
              onChange={(e) => onChange({ providerId, model: e.target.value })}
            >
              <option value="" disabled>
                Choose a model
              </option>
              {models.data.map((m) => (
                <option key={m.id} value={m.id}>
                  {m.id}
                </option>
              ))}
            </Select>
          ) : (
            <Input
              id={id}
              value={model}
              required
              placeholder="for example llama3.2"
              onChange={(e) => onChange({ providerId, model: e.target.value })}
              disabled={!providerId}
            />
          )
        }
      </Field>
    </div>
  );
}
