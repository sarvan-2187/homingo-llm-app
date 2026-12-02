import Link from "next/link";
import type { ReactNode } from "react";
import { ArrowRight } from "lucide-react";

export function Logo({ light = true }: { light?: boolean }) {
  return (
    <Link href="/" className={`text-xl font-bold tracking-tight ${light ? "text-white" : "text-stone-900"}`}>
      Bolo<span className="text-orange-400">.</span>
    </Link>
  );
}

export function Nav({ light = true }: { light?: boolean }) {
  const link = light ? "text-white/80 hover:text-white" : "text-stone-600 hover:text-stone-900";
  return (
    <header className="relative z-20 mx-auto flex w-full max-w-6xl items-center gap-8 px-6 py-5">
      <Logo light={light} />
      <nav className="hidden items-center gap-6 text-sm md:flex">
        <Link href="/#how" className={link}>
          How it works
        </Link>
        <Link href="/#features" className={link}>
          Features
        </Link>
        <Link href="/docs" className={link}>
          Docs
        </Link>
        <Link href="/backstage" className={link}>
          Backstage
        </Link>
      </nav>
      <div className="ml-auto flex items-center gap-3 text-sm">
        <Link href="/docs#quick-start" className={`${link} hidden sm:block`}>
          Run it
        </Link>
        <Link
          href="/dashboard"
          className={`rounded-full px-4 py-2 font-semibold shadow-sm ${
            light ? "bg-white text-stone-900 hover:bg-stone-100" : "bg-stone-900 text-white hover:bg-stone-700"
          }`}
        >
          Open dashboard
        </Link>
      </div>
    </header>
  );
}

/** Dithered dusk sky with a sun and drifting clouds (decoration only). */
export function Sky({ children, className = "" }: { children: ReactNode; className?: string }) {
  return (
    <div className={`bolo-sky overflow-hidden ${className}`}>
      <div className="bolo-sun right-[9%] top-[22%]" aria-hidden />
      <div className="bolo-cloud bolo-drift left-[8%] top-[38%] w-40" aria-hidden />
      <div className="bolo-cloud bolo-drift right-[22%] top-[58%] w-56" style={{ animationDelay: "-5s" }} aria-hidden />
      <div className="bolo-cloud bolo-drift left-[30%] bottom-[8%] w-48 opacity-70" style={{ animationDelay: "-9s" }} aria-hidden />
      {children}
    </div>
  );
}

export function Cta({ note = "Free to run · your keys, your servers" }: { note?: string }) {
  return (
    <div className="flex flex-col items-center gap-3">
      <div className="flex flex-wrap justify-center gap-3">
        <Link
          href="/dashboard"
          className="inline-flex items-center gap-2 rounded-full bg-white px-6 py-3 font-semibold text-stone-900 shadow-lg hover:bg-stone-100"
        >
          Open the dashboard <ArrowRight size={16} />
        </Link>
        <Link
          href="/docs"
          className="inline-flex items-center gap-2 rounded-full border border-white/50 px-6 py-3 font-semibold text-white hover:bg-white/10"
        >
          Read the docs
        </Link>
      </div>
      <p className="text-sm text-white/70">{note}</p>
    </div>
  );
}

export function Footer() {
  return (
    <footer className="border-t border-stone-200 bg-stone-50 text-sm text-stone-600">
      <div className="mx-auto grid max-w-6xl gap-8 px-6 py-10 sm:grid-cols-4">
        <div className="sm:col-span-2">
          <Logo light={false} />
          <p className="mt-2 max-w-sm">
            Any form becomes a phone call. Built for Homingo Hack Days, track C2: voice is the interface.
          </p>
        </div>
        <div className="flex flex-col gap-2">
          <div className="font-semibold text-stone-900">Product</div>
          <Link href="/dashboard">Dashboard</Link>
          <Link href="/backstage">Backstage</Link>
          <Link href="/#features">Features</Link>
        </div>
        <div className="flex flex-col gap-2">
          <div className="font-semibold text-stone-900">Docs</div>
          <Link href="/docs#quick-start">Quick start</Link>
          <Link href="/docs#live-form-fill">Live form fill</Link>
          <Link href="/docs#api">API</Link>
        </div>
      </div>
      <div className="border-t border-stone-200 py-4 text-center text-xs text-stone-500">
        Bolo · self-hosted voice (Asterisk, Pipecat, Whisper, Piper) · partners: Olostep, Crustdata
      </div>
    </footer>
  );
}
