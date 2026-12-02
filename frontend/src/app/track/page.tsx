import type { Metadata } from "next";
import { Suspense } from "react";
import { Footer, Nav, Sky } from "@/components/Site";
import SkyBackdrop from "@/components/SkyBackdrop";
import TrackForm from "./TrackForm";

export const metadata: Metadata = {
  title: "Track your application · Bolo",
  description: "Enter the reference number from your Bolo SMS to see your application's status.",
};

export default function TrackPage() {
  return (
    <main className="landing relative isolate flex min-h-screen flex-col">
      <SkyBackdrop />
      <Sky>
        <Nav />
        <section className="relative z-10 mx-auto w-full max-w-xl px-6 pb-24 pt-10 text-center text-white">
          <h1 className="text-5xl font-semibold leading-[1.05] tracking-tight drop-shadow-sm">Track your application</h1>
          <p className="mx-auto mt-4 max-w-md text-white/85">
            Type the reference number from your SMS, for example BOLO-261202-1F5C.
          </p>
          <Suspense fallback={null}>
            <TrackForm />
          </Suspense>
        </section>
      </Sky>
      <Footer glass />
    </main>
  );
}
