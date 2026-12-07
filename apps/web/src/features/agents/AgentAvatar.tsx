import { cn } from "@/lib/utils";

export function AgentAvatar({
  name,
  avatar,
  className,
}: {
  name: string;
  avatar?: string;
  className?: string;
}) {
  const glyph = (avatar || name.trim()[0] || "?").slice(0, 2).toUpperCase();
  return (
    <span
      aria-hidden
      className={cn(
        "grid size-9 shrink-0 place-items-center rounded-control border border-rule bg-sunken text-sm font-semibold text-ink",
        className,
      )}
    >
      {glyph}
    </span>
  );
}
