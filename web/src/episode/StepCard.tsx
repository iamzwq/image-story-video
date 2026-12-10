import { ArrowRight, Check } from "lucide-react";
import React from "react";
import type { Tone } from "../components/ui";
import { Badge, Card } from "../components/ui";
import { cn } from "../lib/cn";

/** 「下一步」卡片：角标 + 标题 + 说明 + 操作。tone 为 ok 时角标带对勾 */
export const StepCard: React.FC<{ tag: string; tone?: Tone; title: string; children: React.ReactNode }> = ({
  tag,
  tone = "accent",
  title,
  children,
}) => (
  <Card className="flex flex-col gap-3">
    <div className="flex flex-wrap items-center gap-2.5">
      <Badge tone={tone} className="px-2.5 py-0.5 text-label [&_svg]:size-3.5">
        {tone === "ok" ? <Check strokeWidth={3} /> : <ArrowRight strokeWidth={3} />}
        {tag}
      </Badge>
      <h2 className="text-xl">{title}</h2>
    </div>
    {children}
  </Card>
);

export const Actions: React.FC<{ className?: string; children: React.ReactNode }> = ({ className, children }) => (
  <div className={cn("flex flex-wrap items-center gap-3", className)}>{children}</div>
);
