import type { HTMLAttributes } from "react";

import { cn } from "@/lib/utils";

export function Card({ className, ...props }: HTMLAttributes<HTMLDivElement>) {
  return (
    <div
      className={cn(
        "rounded-[24px] border border-slate-200/80 bg-white/80 shadow-[0_14px_36px_rgba(15,23,42,0.05)] backdrop-blur-sm",
        className,
      )}
      {...props}
    />
  );
}
