"use client";

import { useId, useState, type ReactNode } from "react";
import { ChevronDown } from "lucide-react";

/** Accessible accordion row: button header with a chevron, content slides open (grid-rows animation). */
export function Accordion({
  title,
  icon,
  children,
  defaultOpen = false,
}: {
  title: ReactNode;
  icon?: ReactNode;
  children: ReactNode;
  defaultOpen?: boolean;
}) {
  const [open, setOpen] = useState(defaultOpen);
  const id = useId();
  return (
    <div className="rounded-xl border border-stone-200 bg-stone-50/60">
      <h4>
        <button
          type="button"
          aria-expanded={open}
          aria-controls={id}
          onClick={() => setOpen((o) => !o)}
          className="flex w-full items-center gap-2.5 rounded-xl px-4 py-3 text-left text-sm font-semibold text-stone-800 hover:bg-stone-100/70"
        >
          {icon}
          <span className="flex-1">{title}</span>
          <ChevronDown size={16} className={`text-stone-500 transition-transform duration-200 ${open ? "rotate-180" : ""}`} />
        </button>
      </h4>
      <div
        id={id}
        role="region"
        className={`grid transition-[grid-template-rows] duration-200 ease-out ${open ? "grid-rows-[1fr]" : "grid-rows-[0fr]"}`}
      >
        <div className="overflow-hidden">
          <div className="border-t border-stone-200 px-4 py-3">{children}</div>
        </div>
      </div>
    </div>
  );
}
