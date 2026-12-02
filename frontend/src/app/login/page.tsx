import type { Metadata } from "next";
import { Suspense } from "react";
import { Nav } from "@/components/Site";
import SkyBackdrop from "@/components/SkyBackdrop";
import LoginForm from "./LoginForm";

export const metadata: Metadata = { title: "Sign in · Bolo" };

export default function LoginPage() {
  return (
    <main className="landing relative isolate flex min-h-screen flex-col">
      <SkyBackdrop />
      <Nav />
      <section className="relative z-10 mx-auto w-full max-w-md px-6 pb-24 pt-10">
        <h1 className="text-center text-4xl font-semibold tracking-tight text-white drop-shadow">Sign in</h1>
        <Suspense fallback={null}>
          <LoginForm />
        </Suspense>
      </section>
    </main>
  );
}
