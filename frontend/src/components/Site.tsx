import Link from "next/link";
import type { ReactNode } from "react";
import { ArrowRight, ClipboardList, PhoneCall } from "lucide-react";
import NavAccount from "./NavAccount";
import { BoloMark } from "./BoloMark";

export function Logo({ light = true }: { light?: boolean }) {
  return (
    <Link href="/" className={`inline-flex items-center gap-2 text-xl font-bold tracking-tight ${light ? "text-white" : "text-stone-900"}`}>
      <BoloMark size={28} className="shrink-0 drop-shadow-sm" />
      <span>
        Bolo<span className="text-orange-400">.</span>
      </span>
    </Link>
  );
}

export function Nav({ light = true, audience = true }: { light?: boolean; audience?: boolean }) {
  const link = light ? "text-white/80 hover:text-white" : "text-stone-600 hover:text-stone-900";
  return (
    <header className="relative z-20 mx-auto flex w-full max-w-6xl items-center gap-8 px-6 py-5">
      <Logo light={light} />
      <nav className="hidden items-center gap-6 text-sm md:flex">
        {audience ? (
          <>
            <Link href="/apply" className={link}>
              For applicants
            </Link>
            <Link href="/organisations" className={link}>
              For organisations
            </Link>
          </>
        ) : null}
        <Link href="/track" className={link}>
          Track application
        </Link>
        <Link href="/#how" className={link}>
          How it works
        </Link>
        <Link href="/docs" className={link}>
          Docs
        </Link>
      </nav>
      <div className="ml-auto flex items-center gap-3 text-sm">
        <NavAccount light={light} />
      </div>
    </header>
  );
}

/** A see-through band of the landing page: the scrolling sky (SkyBackdrop) shows behind it. */
export function Sky({ children, className = "" }: { children: ReactNode; className?: string }) {
  return <div className={`relative ${className}`}>{children}</div>;
}

export function Cta({ note = "Free to run · your keys, your servers" }: { note?: string }) {
  return (
    <div className="flex flex-col items-center gap-3">
      <div className="flex flex-wrap justify-center gap-3">
        <Link
          href="/organisations"
          className="inline-flex items-center gap-2 rounded-full bg-white px-6 py-3 font-semibold text-stone-900 shadow-lg hover:bg-stone-100"
        >
          Bolo for organisations <ArrowRight size={16} />
        </Link>
        <Link
          href="/apply"
          className="inline-flex items-center gap-2 rounded-full border border-white/50 px-6 py-3 font-semibold text-white hover:bg-white/10"
        >
          Apply by phone
        </Link>
      </div>
      <p className="text-sm text-white/70">{note}</p>
    </div>
  );
}

/** The two ways in: people who apply, and organisations that collect applications. */
export function TwoPaths() {
  return (
    <div className="flex flex-col items-center gap-4">
      <div className="flex flex-wrap justify-center gap-3">
        <Link
          href="/apply"
          className="inline-flex items-center gap-2 rounded-full bg-white px-6 py-3 font-semibold text-stone-900 shadow-lg hover:bg-stone-100"
        >
          <PhoneCall size={17} className="text-teal-700" /> For applicants
        </Link>
        <Link
          href="/organisations"
          className="inline-flex items-center gap-2 rounded-full bg-stone-950 px-6 py-3 font-semibold text-white shadow-lg hover:bg-stone-800"
        >
          <ClipboardList size={17} className="text-orange-300" /> For organisations
        </Link>
      </div>
      <Link href="/login" className="inline-flex items-center gap-1.5 text-sm font-medium text-white/85 hover:text-white">
        Try a demo account <ArrowRight size={14} />
      </Link>
    </div>
  );
}

export function Footer({ glass = false }: { glass?: boolean }) {
  return (
    <footer className={`text-sm ${glass ? "glass border-x-0 border-b-0 text-white/75" : "border-t border-stone-200 bg-stone-50 text-stone-600"}`}>
      <div className="mx-auto grid max-w-6xl gap-8 px-6 py-10 sm:grid-cols-4">
        <div className="sm:col-span-2">
          <Logo light={glass} />
          <p className="mt-2 max-w-sm">
            Any form becomes a phone call. Built for Homingo Hack Days, track C2: voice is the interface.
          </p>
        </div>
        <div className="flex flex-col gap-2">
          <div className={`font-semibold ${glass ? "text-white" : "text-stone-900"}`}>Product</div>
          <Link href="/apply">Apply by phone</Link>
          <Link href="/organisations">For organisations</Link>
          <Link href="/track">Track application</Link>
          <Link href="/me">My applications</Link>
          <Link href="/login">Sign in</Link>
        </div>
        <div className="flex flex-col gap-2">
          <div className={`font-semibold ${glass ? "text-white" : "text-stone-900"}`}>Docs</div>
          <Link href="/docs#quick-start">Quick start</Link>
          <Link href="/docs#live-form-fill">Live form fill</Link>
          <Link href="/docs#api">API</Link>
        </div>
      </div>
      <div className={`py-4 text-center text-xs ${glass ? "border-t border-white/10 text-white/55" : "border-t border-stone-200 text-stone-500"}`}>
        Bolo · self-hosted voice (Asterisk, Pipecat, Whisper, Piper) · partners: Olostep, Crustdata
      </div>
    </footer>
  );
}
