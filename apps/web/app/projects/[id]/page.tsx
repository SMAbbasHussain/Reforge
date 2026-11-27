"use client";

import { useParams } from "next/navigation";
import { Suspense } from "react";

import { PlanningWorkspace } from "@/components/planning-workspace";

export default function ProjectPage() {
  const params = useParams<{ id: string }>();
  return (
    <Suspense
      fallback={
        <div className="coven-workspace coven-route-loading" role="status">
          Loading planning workspace…
        </div>
      }
    >
      <PlanningWorkspace key={params.id} projectId={params.id} />
    </Suspense>
  );
}
