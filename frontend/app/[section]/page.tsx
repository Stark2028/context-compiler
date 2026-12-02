import { notFound } from "next/navigation";
import { Workspace } from "../../components/workspace";
import { ExtraPage } from "../../components/extra";

const sections = ["workspace", "prove", "agent", "evaluations", "memory", "mcp", "settings"];
export function generateStaticParams() { return sections.map(section => ({ section })); }
export async function generateMetadata({ params }: { params: Promise<{ section: string }> }) {
  const { section } = await params;
  return { title: section === "mcp" ? "MCP" : section.charAt(0).toUpperCase() + section.slice(1) };
}
export default async function Page({ params, searchParams }: { params: Promise<{ section: string }>; searchParams: Promise<{ demo?: string }> }) {
  const { section } = await params;
  if (!sections.includes(section)) notFound();
  if (section === "workspace") return <Workspace demo={(await searchParams).demo === "1"} />;
  return <ExtraPage section={section} />;
}
