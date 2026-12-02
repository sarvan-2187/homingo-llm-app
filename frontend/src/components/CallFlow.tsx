import type { LucideIcon } from "lucide-react";
import {
  AudioLines,
  ChevronDown,
  ChevronLeft,
  ChevronRight,
  BadgeCheck,
  BookOpen,
  BrainCircuit,
  Keyboard,
  MessageSquareText,
  MonitorPlay,
  PhoneCall,
  Server,
  Smartphone,
} from "lucide-react";

function Badge({ n }: { n: number }) {
  return (
    <span className="absolute -top-3 left-4 flex h-6 w-6 items-center justify-center rounded-full bg-orange-400 text-xs font-bold text-stone-950 shadow">
      {n}
    </span>
  );
}

function Node({ Icon, title, text, step }: { Icon: LucideIcon; title: string; text: string; step?: number }) {
  return (
    <div className="glass relative w-full rounded-2xl p-4 pt-5 text-white shadow-xl md:h-36 md:w-44">
      {step ? <Badge n={step} /> : null}
      <Icon size={22} className={step === 1 ? "text-orange-300" : "text-teal-300"} />
      <div className="mt-2 font-semibold">{title}</div>
      <div className="mt-0.5 text-xs leading-5 text-white/70">{text}</div>
    </div>
  );
}

/** Animated connector with an arrowhead: points right on wide screens, down on phones. */
function Connector() {
  return (
    <div className="flex shrink-0 items-center justify-center">
      <div className="flex flex-col items-center md:hidden">
        <div className="flow-line flow-v h-7" />
        <ChevronDown size={16} strokeWidth={3} className="-mt-2 text-teal-300" />
      </div>
      <div className="hidden items-center md:flex">
        <div className="flow-line flow-h w-7 lg:w-11" />
        <ChevronRight size={16} strokeWidth={3} className="-ml-2 text-teal-300" />
      </div>
    </div>
  );
}

/** Down arrow into a card. */
function Drop({ className = "h-7" }: { className?: string }) {
  return (
    <div className="flex flex-col items-center">
      <div className={`flow-line flow-v ${className}`} />
      <ChevronDown size={16} strokeWidth={3} className="-mt-2 text-teal-300" />
    </div>
  );
}

const OUTPUTS = [
  { Icon: Keyboard, title: "The real form", text: "Each confirmed answer is typed into the original Tally or Google form in Chrome." },
  { Icon: MonitorPlay, title: "Dashboard and backstage", text: "Staff see every answer, check and typed box live; they can step in." },
  { Icon: MessageSquareText, title: "Receipt", text: "SMS in the caller's language and the filled PDF on WhatsApp." },
];

/** What happens on a call: caller to Bolo, the reply back, then the three results. */
export default function CallFlow() {
  return (
    <div className="mx-auto max-w-6xl">
      {/* 1-4: the answer travels in */}
      <div className="flex flex-col items-center md:flex-row md:justify-center">
        <Node Icon={Smartphone} step={1} title="Caller" text="Any phone, any language. Feature phones too." />
        <Connector />
        <Node Icon={PhoneCall} step={2} title="Asterisk" text="Answers on a SIM line, softphone or browser." />
        <Connector />
        <Node Icon={AudioLines} step={3} title="Whisper" text="Turns speech into text and spots the language." />
        <Connector />
        <div className="glass glass-strong relative w-full rounded-2xl p-4 pt-5 text-white shadow-2xl ring-1 ring-orange-300/50 md:w-72">
          <Badge n={4} />
          <div className="flex items-center gap-2 font-semibold">
            <BrainCircuit size={22} className="text-orange-300" /> Bolo agent
          </div>
          <div className="mt-1 text-xs leading-5 text-white/70">
            Asks one question at a time, checks each answer and reads it back until the caller says yes.
          </div>
          <div className="mt-3 grid grid-cols-3 gap-1.5 text-[11px]">
            {[
              [Server, "AI router"],
              [BadgeCheck, "Crustdata"],
              [BookOpen, "Olostep"],
            ].map(([I, t]) => {
              const Icon = I as LucideIcon;
              return (
                <span key={t as string} className="flex flex-col items-center gap-1 rounded-lg bg-white/10 px-1 py-2">
                  <Icon size={14} className="text-teal-300" /> {t as string}
                </span>
              );
            })}
          </div>
        </div>
      </div>

      {/* 5: the reply travels back to the caller */}
      <div className="mx-auto mt-6 hidden max-w-5xl items-center gap-2 md:flex">
        <div className="flex flex-1 items-center">
          <ChevronLeft size={16} strokeWidth={3} className="-mr-2 shrink-0 text-teal-300" />
          <div className="flow-line flow-h flow-rev flex-1" />
        </div>
        <span className="glass relative shrink-0 rounded-full py-1.5 pl-9 pr-4 text-xs text-white/90">
          <span className="absolute left-1.5 top-1/2 flex h-6 w-6 -translate-y-1/2 items-center justify-center rounded-full bg-orange-400 text-[11px] font-bold text-stone-950">
            5
          </span>
          Piper speaks the reply back in a male voice, in the caller&apos;s language
        </span>
        <div className="flow-line flow-h flow-rev flex-1" />
        <span className="h-2 w-2 shrink-0 rounded-full bg-orange-300" title="from the Bolo agent" />
      </div>

      {/* 6: results, a clean fork from the agent */}
      <div className="mt-8 flex flex-col items-center">
        <div className="flow-line flow-v h-8" />
        <div className="relative grid w-full gap-4 md:grid-cols-3">
          {/* the bar joins the centres of the first and last result */}
          <div className="absolute left-[16.67%] right-[16.67%] top-0 hidden h-0.5 rounded-full bg-white/25 md:block" />
          {OUTPUTS.map(({ Icon, title, text }) => (
            <div key={title} className="flex flex-col items-center">
              <div className="hidden md:block">
                <Drop />
              </div>
              <div className="glass relative w-full flex-1 rounded-2xl p-4 pt-5 text-white shadow-xl">
                <Icon size={22} className="text-teal-300" />
                <div className="mt-2 font-semibold">{title}</div>
                <div className="mt-0.5 text-xs leading-5 text-white/70">{text}</div>
              </div>
            </div>
          ))}
        </div>
      </div>
    </div>
  );
}
