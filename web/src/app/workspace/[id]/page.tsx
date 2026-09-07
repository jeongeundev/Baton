import ConsultWorkspace from "@/components/ConsultWorkspace";

export default async function WorkspacePage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  return <ConsultWorkspace sessionId={id} />;
}
