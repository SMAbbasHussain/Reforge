"use client";

import { useParams } from "next/navigation";
import { Suspense } from "react";

import { BuildTimeline } from "@/components/build-timeline";

export default function BuildPage() {
  const params = useParams<{ id: string }>();
  return (
    <Suspense
      fallback={
        <div className="coven-workspace coven-route-loading" role="status">
          Loading build timeline…
        </div>
      }
    >
      <BuildTimeline key={params.id} projectId={params.id} />
    </Suspense>
  );
}
