"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";

import { DeflyBrand, DeflyMark } from "@/components/defly";
import {
  SidebarMenu,
  SidebarMenuButton,
  SidebarMenuItem,
  useSidebar,
} from "@/components/ui/sidebar";
import { useI18n } from "@/core/i18n/hooks";
import { cn } from "@/lib/utils";

import { NAV_ITEMS } from "./nav-registry";
import { useWorkspaceSidebarExpanded } from "./workspace-sidebar-frame";
import { WorkspaceSidebarTrigger } from "./workspace-sidebar-trigger";

export function WorkspaceHeader({ className }: { className?: string }) {
  const { t } = useI18n();
  const { isMobile } = useSidebar();
  const isSidebarOpen = useWorkspaceSidebarExpanded();
  const pathname = usePathname();
  const newChat = NAV_ITEMS.find((item) => item.key === "new-chat");
  const newChatTarget =
    newChat?.target.kind === "link" ? newChat.target : undefined;
  const NewChatIcon = newChat?.icon;
  return (
    <>
      <div
        className={cn(
          "group/workspace-header flex h-16 flex-col justify-center",
          className,
        )}
      >
        {!isSidebarOpen ? (
          <div className="group-has-data-[collapsible=icon]/sidebar-wrapper:-translate-y flex w-full cursor-pointer items-center justify-center">
            <div
              className={cn(
                "text-primary block pt-1 font-serif group-hover/workspace-header:hidden",
                isMobile && "hidden",
              )}
            >
              <DeflyMark size={26} />
            </div>
            <WorkspaceSidebarTrigger
              className={cn(
                "pl-2",
                !isMobile && "hidden group-hover/workspace-header:block",
              )}
            />
          </div>
        ) : (
          <div className="flex items-center justify-between gap-2">
            <Link href="/workspace/chats/new" className="ml-2 text-lg">
              <DeflyBrand />
            </Link>
            <WorkspaceSidebarTrigger />
          </div>
        )}
      </div>
      <SidebarMenu>
        <SidebarMenuItem>
          {newChat && newChatTarget && NewChatIcon && (
            <SidebarMenuButton
              isActive={newChatTarget.matches(pathname)}
              asChild
            >
              <Link className="text-muted-foreground" href={newChatTarget.href}>
                <NewChatIcon size={16} />
                <span>{newChat.label(t)}</span>
              </Link>
            </SidebarMenuButton>
          )}
        </SidebarMenuItem>
      </SidebarMenu>
    </>
  );
}
