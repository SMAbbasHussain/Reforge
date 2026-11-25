"use client";

import { useParams } from "next/navigation";

import { PlanningWorkspace } from "@/components/planning-workspace";

export default function ProjectPage() {
  const params = useParams<{ id: string }>();
  return <PlanningWorkspace projectId={params.id} />;
}
