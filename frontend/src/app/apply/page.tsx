import type { Metadata } from "next";
import { Footer, Nav, Sky } from "@/components/Site";
import SkyBackdrop from "@/components/SkyBackdrop";
import Directory from "./Directory";

export const metadata: Metadata = {
  title: "Apply by phone · Bolo",
  description: "Organisations you can apply to by phone call, in your own language. No app, no smartphone needed.",
};

export default function ApplyPage() {
  return (
    <main className="landing relative isolate flex min-h-screen flex-col">
      <SkyBackdrop />
      <Sky>
        <Nav />
        <section className="relative z-10 mx-auto max-w-3xl px-6 pb-10 pt-10 text-center text-white">
          <h1 className="text-5xl font-semibold leading-[1.05] tracking-tight drop-shadow-sm sm:text-6xl">
            Apply by phone call.
          </h1>
          <p className="mx-auto mt-5 max-w-2xl text-lg text-white/85">
            Pick an organisation, call the number, and answer in your own language. Bolo reads every answer back,
            sends an SMS receipt, and tells you the status later. Any phone works.
          </p>
        </section>
        <Directory />
      </Sky>
      <Footer glass />
    </main>
  );
}
