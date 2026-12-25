import { Sparkle } from "lucide-react";

export function Brand() {
  return (
    <span className="inline-flex items-center gap-2.5">
      <span className="flex size-6 items-center justify-center rounded-full bg-primary text-on-primary">
        <Sparkle aria-hidden className="size-3.5" />
      </span>
      <span className="text-base font-semibold text-text">Credivision AI</span>
    </span>
  );
}
