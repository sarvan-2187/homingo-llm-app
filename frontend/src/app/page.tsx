import type { Metadata } from "next";
import {
  BadgeCheck,
  BookOpen,
  Check,
  CircleCheck,
  Globe,
  IdCard,
  Keyboard,
  Languages,
  Link2,
  MessageSquareText,
  PhoneCall,
  RotateCcw,
  ShieldCheck,
  UserCog,
  X,
} from "lucide-react";
import { Cta, Footer, Nav, Sky, TwoPaths } from "@/components/Site";
import SkyBackdrop from "@/components/SkyBackdrop";
import CallFlow from "@/components/CallFlow";
import HeroDemo from "@/components/HeroDemo";

export const metadata: Metadata = {
  title: "Bolo · any form becomes a phone call",
  description:
    "Callers speak in their own language; Bolo asks the questions, reads answers back and fills the real form live.",
};

const LANGS = ["Hindi", "Hinglish", "Tamil", "Tanglish", "Telugu", "Kannada", "Malayalam", "English"];
const STACK = ["Asterisk", "Pipecat", "Whisper", "Piper", "Gemini", "Groq", "Olostep", "Crustdata"];

const STEPS = [
  {
    Icon: Link2,
    title: "Paste a form link",
    text: "Tally, Google Forms or any application page. Bolo reads every question, option, page and branch.",
  },
  {
    Icon: PhoneCall,
    title: "People call and talk",
    text: "From any phone, in their own language. Bolo asks one question at a time and reads every answer back.",
  },
  {
    Icon: Keyboard,
    title: "The real form fills itself",
    text: "Each confirmed answer is typed into the original form live. A receipt goes out by SMS and WhatsApp.",
  },
];

const ROWS: { label: string; cells: (boolean | string)[] }[] = [
  { label: "Works on a feature phone", cells: [true, false, true, true] },
  { label: "Any Indian language, mixed freely", cells: [false, false, "Some", true] },
  { label: "Reads every answer back", cells: [false, false, "Sometimes", true] },
  { label: "Fills the real web form", cells: [false, true, false, true] },
  { label: "Open 24 hours", cells: [false, true, false, true] },
  { label: "Cost per form", cells: ["Print + data entry", "Free", "Agent time", "A few paise of AI"] },
];

const FEATURES = [
  { Icon: Languages, title: "Speaks like India talks", text: "Hindi, Tamil, Telugu, Kannada, Malayalam, English and mixes like Hinglish. Callers can pick with the keypad." },
  { Icon: CircleCheck, title: "Reads every answer back", text: "Numbers, dates and emails are read back exactly, built by code so the AI cannot misspeak a digit." },
  { Icon: RotateCcw, title: "Picks up where you left off", text: "Call drops halfway? Call again from the same number and Bolo continues the application." },
  { Icon: IdCard, title: "ID photo check", text: "Bolo texts a link; the caller snaps their ID and Bolo checks the name and date of birth match." },
  { Icon: BookOpen, title: "Answers from the website", text: "Olostep reads the organisation's site before calls, so \"salary kitna milega?\" gets a real answer." },
  { Icon: BadgeCheck, title: "Official names", text: "Crustdata turns \"Infosys\" or a college nickname into the official name, confirmed by the caller." },
  { Icon: MessageSquareText, title: "Receipts that arrive", text: "SMS in the caller's language and script, plus the filled form as a PDF on WhatsApp." },
  { Icon: UserCog, title: "A human in the loop", text: "Staff watch live calls, ask Bolo to re-check an answer, or pass a message to the caller." },
];

function Cell({ v }: { v: boolean | string }) {
  if (v === true) return <Check className="mx-auto text-emerald-300" size={18} />;
  if (v === false) return <X className="mx-auto text-white/30" size={18} />;
  return <span className="text-white/80">{v}</span>;
}

export default function Landing() {
  return (
    <main className="landing relative isolate flex min-h-screen flex-col">
      <SkyBackdrop />
      <Sky>
        <Nav audience={false} />
        <section className="relative z-10 mx-auto max-w-4xl px-6 pb-10 pt-16 text-center text-white">
          <h1 className="text-5xl font-semibold drop-shadow-sm leading-[1.05] tracking-tight sm:text-7xl">
            Any form becomes
            <br />a phone call.
          </h1>
          <p className="mx-auto mt-6 max-w-2xl text-lg text-white/85">
            People call and speak in their own language. Bolo asks the questions, reads every answer back, and fills the
            real form while they talk. No app, no typing, any phone.
          </p>
          <div className="mt-10">
            <TwoPaths />
          </div>
        </section>

        <HeroDemo />

        <section className="relative z-10 mx-auto max-w-5xl px-6 pb-20 text-center text-white">
          <p className="text-sm font-medium text-white drop-shadow">Talks the way callers do</p>
          <div className="mt-4 flex flex-wrap justify-center gap-2">
            {LANGS.map((l) => (
              <span key={l} className="rounded-full bg-white/80 px-4 py-1.5 text-sm font-medium text-stone-900 backdrop-blur">
                {l}
              </span>
            ))}
          </div>
          <p className="mt-10 text-sm font-medium text-white drop-shadow">Built on open, self-hosted voice and the AI you already use</p>
          <div className="mt-4 flex flex-wrap justify-center gap-2">
            {STACK.map((l) => (
              <span key={l} className="rounded-lg bg-stone-900/80 px-3 py-1.5 text-sm text-white">
                {l}
              </span>
            ))}
          </div>
        </section>
      </Sky>

      <Sky>
        <section id="how" className="relative z-10 mx-auto max-w-6xl px-6 py-20 text-white">
          <h2 className="text-center text-4xl font-semibold tracking-tight drop-shadow">How it works</h2>
          <p className="mx-auto mt-3 max-w-2xl text-center text-white/85">
            Three steps, and the people you serve never need a smartphone, an app, or to read and write in English.
          </p>
          <div className="mt-12 flex flex-col items-stretch gap-0 md:flex-row md:items-center">
            {STEPS.map(({ Icon, title, text }, i) => (
              <div key={title} className="flex flex-1 flex-col items-center md:flex-row">
                <div className="glass w-full rounded-2xl p-6 shadow-xl">
                  <div className="flex items-center gap-3">
                    <span className="flex h-10 w-10 items-center justify-center rounded-xl bg-orange-400/90 text-stone-950">
                      <Icon size={20} />
                    </span>
                    <span className="text-sm font-medium text-white/60">Step {i + 1}</span>
                  </div>
                  <h3 className="mt-4 text-lg font-semibold">{title}</h3>
                  <p className="mt-2 text-white/75">{text}</p>
                </div>
                {i < STEPS.length - 1 ? (
                  <>
                    <div className="flow-line flow-v h-8 md:hidden" />
                    <div className="flow-line flow-h hidden w-10 shrink-0 md:block" />
                  </>
                ) : null}
              </div>
            ))}
          </div>
        </section>
      </Sky>

      <Sky className="py-20">
        <section className="relative z-10 mx-auto max-w-5xl px-6">
          <h2 className="text-center text-4xl font-semibold tracking-tight text-white">Why a phone call</h2>
          <p className="mx-auto mt-3 max-w-2xl text-center text-white/80">
            Hundreds of millions of people have a phone but cannot fill a web form. Bolo meets them where they are.
          </p>
          <div className="glass glass-strong mt-10 overflow-x-auto rounded-2xl text-white shadow-2xl">
            <table className="w-full text-sm">
              <thead>
                <tr className="text-white/60">
                  <th className="p-4 text-left font-medium" />
                  <th className="p-4 font-medium">Paper form</th>
                  <th className="p-4 font-medium">Web form</th>
                  <th className="p-4 font-medium">Call centre</th>
                  <th className="bg-orange-400/20 p-4 font-semibold text-orange-200">Bolo</th>
                </tr>
              </thead>
              <tbody>
                {ROWS.map((r) => (
                  <tr key={r.label} className="border-t border-white/10">
                    <td className="p-4 font-medium text-white">{r.label}</td>
                    {r.cells.map((c, i) => (
                      <td key={i} className={`p-4 text-center ${i === 3 ? "bg-orange-400/15 font-medium" : ""}`}>
                        <Cell v={c} />
                      </td>
                    ))}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>
      </Sky>

      <Sky>
        <section id="features" className="relative z-10 mx-auto max-w-6xl px-6 py-20 text-white">
          <h2 className="text-center text-4xl font-semibold tracking-tight drop-shadow">Built for real callers</h2>
          <div className="mt-12 grid gap-5 sm:grid-cols-2 lg:grid-cols-4">
            {FEATURES.map(({ Icon, title, text }) => (
              <div key={title} className="glass rounded-2xl p-5 shadow-xl">
                <Icon size={22} className="text-teal-300" />
                <h3 className="mt-3 font-semibold">{title}</h3>
                <p className="mt-1.5 text-sm text-white/75">{text}</p>
              </div>
            ))}
          </div>
        </section>
      </Sky>

      <Sky>
        <section className="relative z-10 px-6 py-20 text-white">
          <h2 className="text-center text-4xl font-semibold tracking-tight drop-shadow">What happens on a call</h2>
          <p className="mx-auto mt-3 max-w-2xl text-center text-white/85">
            One answer, end to end: from the caller&apos;s voice to a box on the real form, in about two seconds.
          </p>
          <div className="mt-12">
            <CallFlow />
          </div>
          <div className="mx-auto mt-12 flex max-w-4xl flex-wrap justify-center gap-3 text-sm">
            {[
              [ShieldCheck, "Caller audio stays on your server"],
              [Globe, "Only organisation names go to outside services"],
              [CircleCheck, "Submits only forms you allow"],
            ].map(([I, t]) => {
              const Icon = I as typeof ShieldCheck;
              return (
                <span key={t as string} className="glass flex items-center gap-2 rounded-full px-4 py-2">
                  <Icon size={16} className="text-teal-300" /> {t as string}
                </span>
              );
            })}
          </div>
        </section>
      </Sky>

      <Sky className="py-24">
        <section className="relative z-10 mx-auto max-w-3xl px-6 text-center text-white">
          <h2 className="text-4xl font-semibold tracking-tight sm:text-5xl">Turn your next form into a phone number.</h2>
          <p className="mx-auto mt-4 max-w-xl text-white/85">
            Paste a link, call it, and watch the form fill itself. Everything runs on your own machine.
          </p>
          <div className="mt-8">
            <Cta />
          </div>
        </section>
      </Sky>

      <Footer glass />
    </main>
  );
}
