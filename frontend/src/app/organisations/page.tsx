import type { Metadata } from "next";
import Link from "next/link";
import {
  ArrowRight,
  BellRing,
  Building2,
  Eye,
  FileCheck2,
  Link2,
  Lock,
  MessageSquareText,
  PhoneCall,
  ShieldCheck,
  Trash2,
  UserCheck,
} from "lucide-react";
import { Footer, Nav, Sky } from "@/components/Site";
import SkyBackdrop from "@/components/SkyBackdrop";
import CallFlow from "@/components/CallFlow";

export const metadata: Metadata = {
  title: "Bolo for organisations",
  description: "Turn your application form into a phone line. Reach applicants with feature phones, in their language.",
};

const STEPS = [
  { Icon: Link2, title: "Add your form", text: "Paste a Tally, Google Forms or website link, or dial 4444 and build one by talking to Bolo." },
  { Icon: PhoneCall, title: "Applicants call", text: "They dial 9595 and say what they want, or your form's own code (like 9501) to come straight to you." },
  { Icon: Eye, title: "Watch it live", text: "Every call on your dashboard: transcript in English, answers turning green as callers confirm them." },
  { Icon: BellRing, title: "Decide and tell them", text: "Set received, under review, approved, needs a document or rejected. Bolo texts the applicant in their language." },
];

const SAFETY = [
  { Icon: UserCheck, title: "Spoken consent first", text: "Before any question Bolo says who receives the answers and asks the caller to agree. No yes, nothing is saved." },
  { Icon: ShieldCheck, title: "Anti-fraud line on every SMS", text: "\"Bolo never asks for money or OTPs\", in the applicant's language, on every receipt and status message." },
  { Icon: Trash2, title: "Delete my data, by voice", text: "Applicants can say \"mera data hata do\" on a call. A one-time SMS code confirms it; you keep only a stub." },
  { Icon: Lock, title: "Only your applicants", text: "Each organisation signs in to its own dashboard and sees only its own forms, calls and applicants." },
];

export default function OrganisationsPage() {
  return (
    <main className="landing relative isolate flex min-h-screen flex-col">
      <SkyBackdrop />
      <Sky>
        <Nav />
        <section className="relative z-10 mx-auto max-w-3xl px-6 pb-14 pt-10 text-center text-white">
          <p className="inline-flex items-center gap-2 text-sm font-medium text-white/85">
            <Building2 size={16} /> Bolo for organisations
          </p>
          <h1 className="mt-3 text-5xl font-semibold leading-[1.05] tracking-tight drop-shadow-sm sm:text-6xl">
            Your form, as a phone number.
          </h1>
          <p className="mx-auto mt-5 max-w-2xl text-lg text-white/85">
            Half of the people you want to reach will never open a web form. They will make a phone call. Bolo takes
            that call in their language, fills your form, and keeps them posted by SMS.
          </p>
          <div className="mt-8 flex flex-wrap justify-center gap-3">
            <Link href="/login?tab=org" className="inline-flex items-center gap-2 rounded-full bg-white px-6 py-3 font-semibold text-stone-900 shadow-lg hover:bg-stone-100">
              Sign in to your dashboard <ArrowRight size={16} />
            </Link>
            <Link href="/login?tab=org" className="inline-flex items-center gap-2 rounded-full bg-stone-950 px-6 py-3 font-semibold text-white shadow-lg hover:bg-stone-800">
              Try a demo organisation
            </Link>
          </div>
        </section>
      </Sky>

      <Sky className="py-16">
        <section className="relative z-10 mx-auto max-w-5xl px-6 text-white">
          <h2 className="text-center text-4xl font-semibold tracking-tight drop-shadow">How it works</h2>
          <ol className="mt-10 grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
            {STEPS.map(({ Icon, title, text }, i) => (
              <li key={title} className="glass flex flex-col rounded-2xl p-6 shadow-xl">
                <div className="flex items-center gap-3">
                  <span className="flex h-10 w-10 items-center justify-center rounded-xl bg-orange-400/90 text-stone-950">
                    <Icon size={20} />
                  </span>
                  <span className="text-sm font-medium text-white/60">Step {i + 1}</span>
                </div>
                <h3 className="mt-4 text-lg font-semibold">{title}</h3>
                <p className="mt-2 text-sm leading-relaxed text-white/75">{text}</p>
              </li>
            ))}
          </ol>
        </section>
      </Sky>

      <Sky className="py-16">
        <section className="relative z-10 mx-auto max-w-5xl px-6 text-white">
          <h2 className="text-center text-4xl font-semibold tracking-tight drop-shadow">What happens on a call</h2>
          <div className="mt-10">
            <CallFlow />
          </div>
        </section>
      </Sky>

      <Sky className="py-16">
        <section className="relative z-10 mx-auto max-w-5xl px-6 text-white">
          <h2 className="text-center text-4xl font-semibold tracking-tight drop-shadow">Safe for applicants</h2>
          <p className="mx-auto mt-3 max-w-2xl text-center text-white/80">
            Many callers are first-time applicants on a basic phone. Bolo is built so they stay in control.
          </p>
          <div className="mt-10 grid gap-4 sm:grid-cols-2">
            {SAFETY.map(({ Icon, title, text }) => (
              <div key={title} className="glass flex gap-4 rounded-2xl p-6 shadow-xl">
                <span className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-teal-300/90 text-stone-950">
                  <Icon size={20} />
                </span>
                <div>
                  <h3 className="text-lg font-semibold">{title}</h3>
                  <p className="mt-1 text-sm leading-relaxed text-white/75">{text}</p>
                </div>
              </div>
            ))}
          </div>
        </section>
      </Sky>

      <Sky className="py-20">
        <section className="relative z-10 mx-auto max-w-3xl px-6 text-center text-white">
          <h2 className="text-4xl font-semibold tracking-tight">See it with a demo organisation.</h2>
          <p className="mx-auto mt-4 max-w-xl text-white/85">
            SwiftDrop hires delivery partners, NestEasy rents homes, SkillUp runs courses. Sign in as any of them, or as
            the Bolo super-admin who runs the shared line.
          </p>
          <div className="mt-6 flex flex-wrap justify-center gap-x-6 gap-y-2 text-sm text-white/85">
            <span className="inline-flex items-center gap-1.5"><MessageSquareText size={15} /> SMS status updates</span>
            <span className="inline-flex items-center gap-1.5"><FileCheck2 size={15} /> Filled PDF per applicant</span>
          </div>
          <Link href="/login?tab=org" className="mt-8 inline-flex items-center gap-2 rounded-full bg-white px-6 py-3 font-semibold text-stone-900 shadow-lg hover:bg-stone-100">
            Open the demo accounts <ArrowRight size={16} />
          </Link>
        </section>
      </Sky>

      <Footer glass />
    </main>
  );
}
