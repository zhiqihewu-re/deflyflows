"use client";

import { useSearchParams } from "next/navigation";

import { DeflyMark } from "@/components/defly";
import { useI18n } from "@/core/i18n/hooks";
import { flowCopy } from "@/core/i18n/locales/flows";
import { cn } from "@/lib/utils";

export function Welcome({ className }: { className?: string; mode?: string }) {
  const { locale, t } = useI18n();
  const skill = useSearchParams().get("mode") === "skill";
  return (
    <div
      className={cn(
        "flex flex-col items-center gap-4 px-4 pb-3 text-center",
        className,
      )}
    >
      <DeflyMark size={48} />
      <h1 className="text-2xl font-semibold tracking-tight sm:text-3xl">
        {skill ? t.welcome.createYourOwnSkill : flowCopy[locale].greeting}
      </h1>
      {skill && (
        <p className="text-muted-foreground text-sm">
          {t.welcome.createYourOwnSkillDescription}
        </p>
      )}
    </div>
  );
}
