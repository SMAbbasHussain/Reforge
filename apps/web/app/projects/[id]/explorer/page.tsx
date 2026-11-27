"use client";

import { useParams } from "next/navigation";

import { Explorer } from "@/components/explorer";

export default function ExplorerPage() {
  const params = useParams<{ id: string }>();
  return <Explorer key={params.id} projectId={params.id} />;
}
