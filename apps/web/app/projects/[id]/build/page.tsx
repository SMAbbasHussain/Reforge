"use client";

import { useParams } from "next/navigation";

import { BuildTimeline } from "@/components/build-timeline";

export default function BuildPage() {
  const params = useParams<{ id: string }>();
  return <BuildTimeline projectId={params.id} />;
}
