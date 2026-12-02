import type { Metadata } from "next";
import {
  BadgeCheck,
  BookOpen,
  Check,
  CircleCheck,
  FileText,
  Globe,
  IdCard,
  Keyboard,
  Languages,
  Link2,
  MessageSquareText,
  Phone,
  PhoneCall,
  RotateCcw,
  ShieldCheck,
  UserCog,
  X,
} from "lucide-react";
import { Cta, Footer, Nav, Sky } from "@/components/Site";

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
  if (v === true) return <Check className="mx-auto text-emerald-600" size={18} />;
  if (v === false) return <X className="mx-auto text-stone-300" size={18} />;
  return <span className="text-stone-600">{v}</span>;
}

export default function Landing() {
  return (
    <main className="flex min-h-screen flex-col bg-white">
      <Sky>
        <Nav />
        <section className="relative z-10 mx-auto max-w-4xl px-6 pb-10 pt-16 text-center text-white">
          <h1 className="text-5xl font-semibold leading-[1.05] tracking-tight sm:text-7xl">
            Any form becomes
            <br />a phone call.
          </h1>
          <p className="mx-auto mt-6 max-w-2xl text-lg text-white/85">
            People call and speak in their own language. Bolo asks the questions, reads every answer back, and fills the
            real form while they talk. No app, no typing, any phone.
          </p>
          <div className="mt-8">
            <Cta note="Self-hosted voice · up in minutes · your keys, your servers" />
          </div>
        </section>

        <section className="relative z-10 mx-auto grid max-w-5xl gap-4 px-6 pb-16 md:grid-cols-5">
          <div className="rounded-2xl bg-stone-950/90 p-5 text-sm text-stone-100 shadow-2xl ring-1 ring-white/10 md:col-span-2">
            <div className="mb-3 flex items-center gap-2 text-xs text-stone-400">
              <Phone size={14} className="text-emerald-400" /> Live call · Hinglish · 1:42
            </div>
            <div className="space-y-2">
              <p className="w-fit max-w-[90%] rounded-xl bg-teal-900/70 px-3 py-2">College ka naam batayiye?</p>
              <p className="ml-auto w-fit max-w-[90%] rounded-xl bg-amber-500/90 px-3 py-2 text-stone-950">
                Anna University se hoon
              </p>
              <p className="w-fit max-w-[90%] rounded-xl bg-teal-900/70 px-3 py-2">
                Anna University, Chennai. Sahi hai?
              </p>
              <p className="ml-auto w-fit rounded-xl bg-amber-500/90 px-3 py-2 text-stone-950">Haan</p>
            </div>
          </div>
          <div className="rounded-2xl bg-white p-5 text-sm shadow-2xl md:col-span-3">
            <div className="mb-3 flex items-center gap-2 text-xs text-stone-500">
              <FileText size={14} /> tally.so · Hackathon registration · typing live
            </div>
            {[
              ["Team name", "Byte Bandits", true],
              ["Number of participants", "2", true],
              ["College / Institute", "Anna University", true],
              ["Leader email", "ravi.kumar@gmail.com", false],
            ].map(([label, value, done]) => (
              <div key={label as string} className="mb-2">
                <div className="text-xs text-stone-500">{label}</div>
                <div
                  className={`mt-0.5 flex items-center rounded-lg border px-3 py-2 ${
                    done ? "border-emerald-300 bg-emerald-50" : "border-amber-300 bg-amber-50"
                  }`}
                >
                  <span className={done ? "" : "bolo-typing"}>{value}</span>
                  {done ? <Check size={14} className="ml-auto text-emerald-600" /> : null}
                </div>
              </div>
            ))}
          </div>
        </section>

        <section className="relative z-10 mx-auto max-w-5xl px-6 pb-20 text-center text-stone-900">
          <p className="text-sm font-medium text-stone-800">Talks the way callers do</p>
          <div className="mt-4 flex flex-wrap justify-center gap-2">
            {LANGS.map((l) => (
              <span key={l} className="rounded-full bg-white/60 px-4 py-1.5 text-sm font-medium text-stone-900 backdrop-blur">
                {l}
              </span>
            ))}
          </div>
          <p className="mt-10 text-sm font-medium text-stone-800">Built on open, self-hosted voice and the AI you already use</p>
          <div className="mt-4 flex flex-wrap justify-center gap-2">
            {STACK.map((l) => (
              <span key={l} className="rounded-lg bg-stone-900/80 px-3 py-1.5 text-sm text-white">
                {l}
              </span>
            ))}
          </div>
        </section>
      </Sky>

      <section id="how" className="mx-auto max-w-6xl px-6 py-20">
        <h2 className="text-center text-4xl font-semibold tracking-tight text-stone-900">How it works</h2>
        <p className="mx-auto mt-3 max-w-2xl text-center text-stone-600">
          Three steps, and the people you serve never need a smartphone, an app, or to read and write in English.
        </p>
        <div className="mt-12 grid gap-6 md:grid-cols-3">
          {STEPS.map(({ Icon, title, text }, i) => (
            <div key={title} className="rounded-2xl border border-stone-200 p-6">
              <div className="flex items-center gap-3">
                <span className="flex h-10 w-10 items-center justify-center rounded-xl bg-orange-100 text-orange-600">
                  <Icon size={20} />
                </span>
                <span className="text-sm font-medium text-stone-400">Step {i + 1}</span>
              </div>
              <h3 className="mt-4 text-lg font-semibold text-stone-900">{title}</h3>
              <p className="mt-2 text-stone-600">{text}</p>
            </div>
          ))}
        </div>
      </section>

      <Sky className="py-20">
        <section className="relative z-10 mx-auto max-w-5xl px-6">
          <h2 className="text-center text-4xl font-semibold tracking-tight text-white">Why a phone call</h2>
          <p className="mx-auto mt-3 max-w-2xl text-center text-white/80">
            Hundreds of millions of people have a phone but cannot fill a web form. Bolo meets them where they are.
          </p>
          <div className="mt-10 overflow-x-auto rounded-2xl bg-white/95 shadow-2xl">
            <table className="w-full text-sm">
              <thead>
                <tr className="text-stone-500">
                  <th className="p-4 text-left font-medium" />
                  <th className="p-4 font-medium">Paper form</th>
                  <th className="p-4 font-medium">Web form</th>
                  <th className="p-4 font-medium">Call centre</th>
                  <th className="bg-orange-50 p-4 font-semibold text-stone-900">Bolo</th>
                </tr>
              </thead>
              <tbody>
                {ROWS.map((r) => (
                  <tr key={r.label} className="border-t border-stone-100">
                    <td className="p-4 font-medium text-stone-800">{r.label}</td>
                    {r.cells.map((c, i) => (
                      <td key={i} className={`p-4 text-center ${i === 3 ? "bg-orange-50 font-medium" : ""}`}>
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

      <section id="features" className="mx-auto max-w-6xl px-6 py-20">
        <h2 className="text-center text-4xl font-semibold tracking-tight text-stone-900">Built for real callers</h2>
        <div className="mt-12 grid gap-5 sm:grid-cols-2 lg:grid-cols-4">
          {FEATURES.map(({ Icon, title, text }) => (
            <div key={title} className="rounded-2xl border border-stone-200 p-5">
              <Icon size={22} className="text-teal-700" />
              <h3 className="mt-3 font-semibold text-stone-900">{title}</h3>
              <p className="mt-1.5 text-sm text-stone-600">{text}</p>
            </div>
          ))}
        </div>
      </section>

      <section className="border-y border-stone-200 bg-stone-50">
        <div className="mx-auto max-w-6xl px-6 py-16">
          <h2 className="text-center text-3xl font-semibold tracking-tight text-stone-900">What happens on a call</h2>
          <div className="mt-10 flex flex-wrap items-center justify-center gap-3 text-sm">
            {[
              ["Phone", "SIM, softphone or browser"],
              ["Asterisk", "answers the call"],
              ["Whisper", "hears any language"],
              ["Bolo agent", "asks, checks, reads back"],
              ["Chrome", "types into the real form"],
              ["SMS · WhatsApp", "receipt and PDF"],
            ].map(([t, s], i, all) => (
              <div key={t} className="flex items-center gap-3">
                <div className="rounded-xl border border-stone-200 bg-white px-4 py-3 text-center shadow-sm">
                  <div className="font-semibold text-stone-900">{t}</div>
                  <div className="text-xs text-stone-500">{s}</div>
                </div>
                {i < all.length - 1 ? <span className="text-stone-400">→</span> : null}
              </div>
            ))}
          </div>
          <div className="mt-8 flex flex-wrap justify-center gap-6 text-sm text-stone-600">
            <span className="flex items-center gap-2">
              <ShieldCheck size={16} className="text-teal-700" /> Caller audio stays on your server
            </span>
            <span className="flex items-center gap-2">
              <Globe size={16} className="text-teal-700" /> Only organisation names go to outside services
            </span>
            <span className="flex items-center gap-2">
              <CircleCheck size={16} className="text-teal-700" /> Submits only forms you allow
            </span>
          </div>
        </div>
      </section>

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

      <Footer />
    </main>
  );
}
