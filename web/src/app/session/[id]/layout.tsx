import WorkspaceProvider from "@/components/WorkspaceProvider";
import WorkspaceShell from "@/components/WorkspaceShell";

export default async function SessionLayout({
  children,
  params,
}: {
  children: React.ReactNode;
  params: Promise<{ id: string }>;
}) {
  const { id } = await params;
  return (
    <WorkspaceProvider sessionId={id}>
      <WorkspaceShell>{children}</WorkspaceShell>
    </WorkspaceProvider>
  );
}
