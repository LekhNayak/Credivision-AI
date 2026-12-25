import { TriangleAlert } from "lucide-react";

/** UX-07: stays on every screen. */
export function DemoBanner({ text }: { text: string }) {
  return (
    <p className="sticky top-0 z-40 flex items-center justify-center gap-2 border-b border-warning-line bg-warning-soft px-4 py-1.5 text-center text-xs font-medium text-warning">
      <TriangleAlert aria-hidden className="size-3.5 shrink-0" />
      {text}
    </p>
  );
}
