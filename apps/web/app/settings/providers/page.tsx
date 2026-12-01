import type { Metadata } from "next";

import { ProviderKeys } from "@/components/settings/provider-keys";
import "./providers.css";

export const metadata: Metadata = {
  title: "Provider keys · Reforge",
  description: "Use your own model provider credentials with Reforge.",
};

export default function ProviderSettingsPage() {
  return <ProviderKeys />;
}
