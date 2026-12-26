"use client";
import { Files, ClipboardList, FileCheck2, Presentation } from "lucide-react";

import { Button } from "@/components/ui/button";
import {
  DropdownMenu,
  DropdownMenuTrigger,
  DropdownMenuContent,
  DropdownMenuItem,
} from "@/components/ui/dropdown-menu";
import { useI18n } from "@/core/i18n/hooks";
import { flowCopy } from "@/core/i18n/locales/flows";

import { useFlowSelection } from "./flow-selection";
import { useFlowsEditor } from "./flows-ui";

const kinds = ["review", "commission", "deck"] as const;
const icons = {
  review: FileCheck2,
  commission: ClipboardList,
  deck: Presentation,
};
export function FlowMenu() {
  const editor = useFlowsEditor();
  const { locale } = useI18n();
  const copy = flowCopy[locale];
  const { kind: active, documentId, onSelect } = useFlowSelection();
  if (!editor) return null;
  const blocked =
    editor.busy ||
    editor.dirty ||
    !!editor.prompt ||
    !!editor.imports.csv ||
    !!editor.imports.source;
  return (
    <DropdownMenu>
      <DropdownMenuTrigger asChild>
        <Button
          variant="ghost"
          size="icon"
          aria-label={editor.t.panel}
          title={editor.t.panel}
        >
          <Files />
        </Button>
      </DropdownMenuTrigger>
      <DropdownMenuContent align="end">
        {editor.doc && (
          <DropdownMenuItem onSelect={() => editor.setOpen(true)}>
            {editor.t.open} · {editor.doc.title}
          </DropdownMenuItem>
        )}
        {editor.documents
          .filter((d) => d.id !== documentId)
          .map((d) => (
            <DropdownMenuItem
              key={d.id}
              disabled={blocked}
              onSelect={() => onSelect(d.id)}
            >
              {d.title} · V{d.revision}
            </DropdownMenuItem>
          ))}
        {kinds.map((kind) => {
          const Icon = icons[kind];
          return (
            <DropdownMenuItem
              key={kind}
              disabled={blocked}
              onSelect={() => {
                if (active === kind && !documentId) {
                  editor.setOpen(true);
                  return;
                }
                const url = new URL(window.location.href);
                url.searchParams.delete("document");
                url.searchParams.set("flow", kind);
                window.history.replaceState(null, "", url);
              }}
            >
              <Icon />
              {copy[kind]}
            </DropdownMenuItem>
          );
        })}
      </DropdownMenuContent>
    </DropdownMenu>
  );
}
