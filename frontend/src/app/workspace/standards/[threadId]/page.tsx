import { StandardsAssistant } from "@/flows/apps/standards-assistant";

export default async function Page({
  params,
}: {
  params: Promise<{ threadId: string }>;
}) {
  const { threadId } = await params;
  return <StandardsAssistant threadId={threadId} />;
}
