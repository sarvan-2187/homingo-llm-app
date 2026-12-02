"use client";

import { useEffect, useRef, useState } from "react";
import { ArrowRight, AudioLines, BadgeCheck, Check, Globe, Lock, Phone } from "lucide-react";

type Msg = { who: "bolo" | "caller"; text: string; tag?: { text: string; tone: "crustdata" | "olostep" } };
type Step =
  | { kind: "say"; msg: Msg; wait: number }
  | { kind: "type"; field: number; value: string }
  | { kind: "confirm"; field: number }
  | { kind: "submit" };

const FIELDS = [
  { label: "Team name", placeholder: "Type your answer here..." },
  { label: "Number of participants", placeholder: "0" },
  { label: "College / Institute", placeholder: "Type your answer here..." },
  { label: "Team leader email", placeholder: "name@example.com" },
];

const SCRIPT: Step[] = [
  { kind: "say", msg: { who: "bolo", text: "Namaste! Team ka naam kya hai?" }, wait: 1100 },
  { kind: "say", msg: { who: "caller", text: "Byte Bandits" }, wait: 700 },
  { kind: "type", field: 0, value: "Byte Bandits" },
  { kind: "say", msg: { who: "bolo", text: "Byte Bandits. Sahi hai?" }, wait: 900 },
  { kind: "say", msg: { who: "caller", text: "Haan" }, wait: 500 },
  { kind: "confirm", field: 0 },
  { kind: "say", msg: { who: "bolo", text: "Kitne log hain team mein?" }, wait: 1000 },
  { kind: "say", msg: { who: "caller", text: "Do log" }, wait: 600 },
  { kind: "type", field: 1, value: "2" },
  { kind: "confirm", field: 1 },
  { kind: "say", msg: { who: "caller", text: "Ek sawaal: prize kitna hai?" }, wait: 900 },
  {
    kind: "say",
    msg: { who: "bolo", text: "Website ke hisaab se pehla prize ₹50,000 hai. Ab college ka naam?",
      tag: { text: "From the website · Olostep", tone: "olostep" } },
    wait: 1500,
  },
  { kind: "say", msg: { who: "caller", text: "Anna University se hoon" }, wait: 700 },
  { kind: "say", msg: { who: "bolo", text: "Anna University, Chennai. Sahi hai?", tag: { text: "Official name · Crustdata", tone: "crustdata" } }, wait: 900 },
  { kind: "say", msg: { who: "caller", text: "Haan" }, wait: 400 },
  { kind: "type", field: 2, value: "Anna University" },
  { kind: "confirm", field: 2 },
  { kind: "say", msg: { who: "bolo", text: "Leader ka email?" }, wait: 900 },
  { kind: "say", msg: { who: "caller", text: "ravi dot kumar at gmail dot com" }, wait: 700 },
  { kind: "type", field: 3, value: "ravi.kumar@gmail.com" },
  { kind: "say", msg: { who: "bolo", text: "r a v i dot k u m a r at gmail dot com. Sahi hai?" }, wait: 1100 },
  { kind: "say", msg: { who: "caller", text: "Haan, sahi hai" }, wait: 500 },
  { kind: "confirm", field: 3 },
  { kind: "submit" },
];

const FINAL = {
  values: ["Byte Bandits", "2", "Anna University", "ravi.kumar@gmail.com"],
  done: [true, true, true, true],
};

const sleep = (ms: number) => new Promise((r) => setTimeout(r, ms));

/** Landing hero: a scripted call on the left fills a Tally-style form on the right, letter by letter. */
export default function HeroDemo() {
  const [msgs, setMsgs] = useState<Msg[]>([]);
  const [values, setValues] = useState<string[]>(["", "", "", ""]);
  const [done, setDone] = useState<boolean[]>([false, false, false, false]);
  const [active, setActive] = useState<number | null>(null);
  const [submitted, setSubmitted] = useState(false);
  const [pressing, setPressing] = useState(false);
  const [seconds, setSeconds] = useState(0);
  const chatRef = useRef<HTMLDivElement>(null);
  const bodyRef = useRef<HTMLDivElement>(null);
  const fieldRefs = useRef<(HTMLDivElement | null)[]>([]);
  const submitRef = useRef<HTMLSpanElement>(null);
  const [cursor, setCursor] = useState<{ x: number; y: number } | null>(null);

  useEffect(() => {
    let alive = true;
    const reduced = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    async function play() {
      if (reduced) {
        setMsgs(SCRIPT.flatMap((s) => (s.kind === "say" ? [s.msg] : [])).slice(-4));
        setValues(FINAL.values);
        setDone(FINAL.done);
        return;
      }
      while (alive) {
        setMsgs([]);
        setValues(["", "", "", ""]);
        setDone([false, false, false, false]);
        setSubmitted(false);
        setActive(null);
        setSeconds(0);
        setCursor(null);
        await sleep(600);
        for (const step of SCRIPT) {
          if (!alive) return;
          if (step.kind === "say") {
            setMsgs((m) => [...m, step.msg]);
            await sleep(step.wait);
          } else if (step.kind === "type") {
            setActive(step.field);
            for (let i = 1; i <= step.value.length && alive; i++) {
              setValues((v) => v.map((x, j) => (j === step.field ? step.value.slice(0, i) : x)));
              await sleep(55 + Math.random() * 45);
            }
            await sleep(300);
          } else if (step.kind === "confirm") {
            setDone((d) => d.map((x, j) => (j === step.field ? true : x)));
            setActive(null);
            await sleep(500);
          } else {
            setPressing(true);
            await sleep(450);
            setPressing(false);
            setSubmitted(true);
            setMsgs((m) => [...m, { who: "bolo", text: "Form jama ho gaya. Reference BOLO-7K2Q. SMS aa raha hai." }]);
            await sleep(5000);
          }
        }
      }
    }
    play();
    const t = setInterval(() => setSeconds((s) => s + 1), 1000);
    return () => {
      alive = false;
      clearInterval(t);
    };
  }, []);

  useEffect(() => {
    chatRef.current?.scrollTo({ top: chatRef.current.scrollHeight, behavior: "smooth" });
  }, [msgs]);

  // Bolo's cursor glides to the field being typed, then to Submit.
  useEffect(() => {
    const body = bodyRef.current;
    const target = pressing || submitted ? submitRef.current : active !== null ? fieldRefs.current[active] : null;
    if (!body || !target) return;
    const b = body.getBoundingClientRect();
    const r = target.getBoundingClientRect();
    const id = requestAnimationFrame(() =>
      setCursor({ x: r.left - b.left + Math.min(r.width * 0.55, 220), y: r.top - b.top + r.height * 0.6 }),
    );
    return () => cancelAnimationFrame(id);
  }, [active, pressing, submitted]);

  const working = !submitted && (active !== null || msgs.length > 0);
  const mm = `${Math.floor(seconds / 60)}:${String(seconds % 60).padStart(2, "0")}`;
  const filled = done.filter(Boolean).length;

  return (
    <section className="relative z-10 mx-auto grid max-w-5xl gap-4 px-6 pb-16 md:grid-cols-5" aria-label="Example call filling a web form">
      {/* the call */}
      <div className="flex h-[34rem] flex-col rounded-3xl bg-stone-950/95 p-5 text-sm text-stone-100 shadow-2xl ring-1 ring-white/10 md:col-span-2">
        <div className="flex items-center gap-2 text-xs text-stone-400">
          <span className="relative flex h-2.5 w-2.5">
            <span className="absolute inline-flex h-full w-full animate-ping rounded-full bg-emerald-400 opacity-60" />
            <span className="relative inline-flex h-2.5 w-2.5 rounded-full bg-emerald-400" />
          </span>
          <Phone size={13} className="text-emerald-400" /> Live call · Hinglish
          <span className="ml-auto font-mono tabular-nums">{mm}</span>
        </div>
        <div ref={chatRef} className="mt-4 flex-1 space-y-2.5 overflow-y-auto pr-1 [scrollbar-width:none]">
          {msgs.map((m, i) => (
            <div key={i} className={`hero-msg flex ${m.who === "caller" ? "justify-end" : ""}`}>
              <div
                className={`max-w-[85%] rounded-2xl px-3.5 py-2 leading-snug ${
                  m.who === "caller" ? "rounded-br-md bg-amber-500 text-stone-950" : "rounded-bl-md bg-teal-900/80"
                }`}
              >
                {m.text}
                {m.tag ? (
                  <span
                    className={`mt-1.5 flex w-fit items-center gap-1 rounded-full px-2 py-0.5 text-[11px] font-semibold ${
                      m.tag.tone === "olostep" ? "bg-sky-400/20 text-sky-200" : "bg-violet-500/20 text-violet-200"
                    }`}
                  >
                    {m.tag.tone === "olostep" ? <Globe size={12} /> : <BadgeCheck size={12} />} {m.tag.text}
                  </span>
                ) : null}
              </div>
            </div>
          ))}
        </div>
      </div>

      {/* the real web form, Tally style */}
      <div className="relative md:col-span-3">
        <div
          className={`absolute -top-3 right-6 z-20 flex items-center gap-2 rounded-full px-4 py-1.5 text-sm font-semibold text-white shadow-lg transition-colors duration-300 ${
            submitted ? "bg-emerald-600" : "bg-orange-600"
          }`}
        >
          {submitted ? <Check size={15} strokeWidth={3} /> : <AudioLines size={15} className="hero-pulse" />}
          {submitted ? "Bolo submitted the form" : "Bolo is filling this form"}
        </div>
      <div
        className={`flex h-[34rem] flex-col overflow-hidden rounded-3xl bg-white shadow-2xl transition-shadow duration-500 ${
          working ? "hero-glow ring-2 ring-orange-500" : submitted ? "ring-2 ring-emerald-500" : ""
        }`}
      >
        <div className="flex items-center gap-2 border-b border-stone-100 bg-stone-50 px-4 py-2.5">
          <span className="flex gap-1.5">
            <span className="h-2.5 w-2.5 rounded-full bg-stone-300" />
            <span className="h-2.5 w-2.5 rounded-full bg-stone-300" />
            <span className="h-2.5 w-2.5 rounded-full bg-stone-300" />
          </span>
          <span className="ml-2 flex items-center gap-1.5 rounded-md bg-white px-3 py-1 text-xs text-stone-500 ring-1 ring-stone-200">
            <Lock size={11} /> tally.so/r/hackathon
          </span>
          <span className="ml-3 text-[11px] font-medium text-stone-400">{filled}/4 answered</span>
        </div>
        <div ref={bodyRef} className="relative flex-1 overflow-hidden px-7 pb-6 pt-8 text-stone-900">
          {cursor ? (
            <svg
              aria-hidden
              width="22"
              height="22"
              viewBox="0 0 24 24"
              className="pointer-events-none absolute z-10 drop-shadow-md transition-all duration-700 ease-in-out"
              style={{ left: cursor.x, top: cursor.y }}
            >
              <path d="M3 2l7.5 19 2.6-7.9L21 10.5z" fill="#ea580c" stroke="white" strokeWidth="1.5" strokeLinejoin="round" />
            </svg>
          ) : null}
          <h3 className="text-2xl font-bold tracking-tight">Hackathon registration</h3>
          <p className="mt-1 text-sm text-stone-500">Bolo is filling this in while the caller talks.</p>
          <div className="mt-5 space-y-3.5">
            {FIELDS.map((f, i) => {
              const isActive = active === i;
              return (
                <div key={f.label} ref={(el) => { fieldRefs.current[i] = el; }}>
                  <div className="mb-1.5 text-[15px] font-semibold">
                    {f.label} <span className="text-red-500">*</span>
                  </div>
                  <div
                    className={`flex h-10 items-center rounded-lg border bg-white px-3 text-[15px] transition-all duration-200 ${
                      isActive
                        ? "border-sky-500 ring-4 ring-sky-500/15"
                        : done[i]
                          ? "border-emerald-300"
                          : "border-stone-200"
                    }`}
                  >
                    {values[i] ? (
                      <span>{values[i]}</span>
                    ) : (
                      <span className="text-stone-400">{f.placeholder}</span>
                    )}
                    {isActive ? <span className="hero-caret ml-px h-5 w-[2px] bg-sky-600" /> : null}
                    {done[i] ? (
                      <span className="hero-check ml-auto flex h-5 w-5 items-center justify-center rounded-full bg-emerald-500 text-white">
                        <Check size={13} strokeWidth={3} />
                      </span>
                    ) : null}
                  </div>
                </div>
              );
            })}
          </div>
          <div className="mt-5 flex items-center gap-3">
            <span
              ref={submitRef}
              className={`inline-flex items-center gap-1.5 rounded-lg px-4 py-2 text-sm font-semibold text-white transition-all duration-200 ${
                submitted ? "bg-emerald-600" : "bg-stone-900"
              } ${pressing ? "scale-95 opacity-80" : ""}`}
            >
              {submitted ? (
                <>
                  <Check size={15} /> Submitted
                </>
              ) : (
                <>
                  Submit <ArrowRight size={15} />
                </>
              )}
            </span>
            {submitted ? <span className="hero-msg text-sm text-stone-500">Receipt sent by SMS · BOLO-7K2Q</span> : null}
          </div>
        </div>
      </div>
      </div>
    </section>
  );
}
