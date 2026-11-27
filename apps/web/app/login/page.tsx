import { LoginForm } from "@/components/login-form";
import { Suspense } from "react";

export default function LoginPage() {
  return (
    <Suspense
      fallback={
        <div className="coven-workspace coven-route-loading" role="status">
          Opening Reforge…
        </div>
      }
    >
      <LoginForm />
    </Suspense>
  );
}
