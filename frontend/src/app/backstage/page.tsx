"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useRouter } from "next/navigation";
import { isStaff, useSession } from "@/lib/auth";
import { AudioLines, BrainCircuit, BadgeCheck, MessageSquareReply, Keyboard, Cpu, Globe, Phone } from "lucide-react";
import { api, applyEvent, langName, wsUrl, type BoloEvent, type Call, type Calls } from "@/lib/bolo";

type Stage = "heard" | "understood" | "checked" | "readback" | "typed";
type Timeline = Record<string, Partial<Record<Stage, number>> & { heard_text?: string }>;

const STAGES: { key: Stage; label: string; Icon: typeof AudioLines }[] = [
  { key: "heard", label: "Heard", Icon: AudioLines },
  { key: "understood", label: "Understood", Icon: BrainCircuit },
  { key: "checked", label: "Checked", Icon: BadgeCheck },
  { key: "readback", label: "Read back", Icon: MessageSquareReply },
  { key: "typed", label: "Typed into form", Icon: Keyboard },
];

/** Backstage: how each answer travels from the caller's voice into the real form. For the second laptop. */
export default function Backstage() {
  const session = useSession();
  const router = useRouter();
  useEffect(() => {
    if (session === null || (session && !isStaff(session))) router.replace("/login?tab=org&next=/backstage");
  }, [session, router]);
  const [calls, setCalls] = useState<Calls>({});
  const [times, setTimes] = useState<Record<string, Timeline>>({});
  const lastCaller = useRef<Record<string, string>>({});
  const [connected, setConnected] = useState(false);
  const [now, setNow] = useState(0);

  const stamp = useCallback((callId: string, fieldId: string, stage: Stage, extra?: { heard_text?: string }) => {
    setTimes((t) => {
      const call = t[callId] ?? {};
      const f = call[fieldId] ?? {};
      if (f[stage]) return t;
      return { ...t, [callId]: { ...call, [fieldId]: { ...f, [stage]: Date.now(), ...extra } } };
    });
  }, []);

  useEffect(() => {
    const tick = () => setNow(Date.now());
    const first = setTimeout(tick, 0);
    const id = setInterval(tick, 1000);
    return () => {
      clearTimeout(first);
      clearInterval(id);
    };
  }, []);

  useEffect(() => {
    api<Call[]>("/api/calls")
      .then((list) => setCalls(Object.fromEntries(list.map((c) => [c.id, c]))))
      .catch(() => {});
    let ws: WebSocket | null = null;
    let retry: ReturnType<typeof setTimeout>;
    let stopped = false;
    const connect = () => {
      ws = new WebSocket(wsUrl());
      ws.onopen = () => setConnected(true);
      ws.onclose = () => {
        setConnected(false);
        if (!stopped) retry = setTimeout(connect, 1500);
      };
      ws.onmessage = (m) => {
        const ev = JSON.parse(m.data) as BoloEvent;
        if (!ev.call_id) return;
        if (ev.type === "transcript" && ev.line.role === "caller") lastCaller.current[ev.call_id] = ev.line.text;
        if (ev.type === "field" && ev.state.value != null) {
          stamp(ev.call_id, ev.field_id, "heard", { heard_text: lastCaller.current[ev.call_id] });
          stamp(ev.call_id, ev.field_id, "understood");
          if (ev.state.confirmed) stamp(ev.call_id, ev.field_id, "readback");
        }
        if (ev.type === "lookup") stamp(ev.call_id, ev.field_id, "checked");
        if (ev.type === "typed" && ev.field_id && ev.status === "typed") stamp(ev.call_id, ev.field_id, "typed");
        setCalls((cs) => {
          if (ev.type !== "call_started" && !cs[ev.call_id]) {
            api<Call>(`/api/calls/${ev.call_id}`)
              .then((snap) => setCalls((c2) => ({ ...c2, [snap.id]: snap })))
              .catch(() => {});
            return cs;
          }
          return applyEvent(cs, ev);
        });
      };
    };
    connect();
    return () => {
      stopped = true;
      clearTimeout(retry);
      ws?.close();
    };
  }, [stamp]);

  const call = useMemo(() => {
    const list = Object.values(calls).filter((c) => c.form_id !== "__builder__");
    const live = list.filter((c) => c.status === "active").sort((a, b) => b.started_at - a.started_at);
    return live[0] ?? list.sort((a, b) => b.started_at - a.started_at)[0];
  }, [calls]);

  if (!call)
    return (
      <main className="flex min-h-screen items-center justify-center bg-stone-950 text-stone-400">
        Waiting for a call {connected ? "" : "(connecting to Bolo...)"}
      </main>
    );

  const tl = times[call.id] ?? {};
  const shown = call.fields.filter((f) => f.visible !== false);
  const answered = shown.filter((f) => f.value != null);
  const lastAgent = [...call.transcript].reverse().find((l) => l.role === "agent")?.text;
  const lastCallerLine = [...call.transcript].reverse().find((l) => l.role === "caller")?.text;
  const elapsed = now
    ? Math.max(0, Math.floor(((call.ended_at ? call.ended_at * 1000 : now) - call.started_at * 1000) / 1000))
    : 0;
  const typedCount = Object.values(call.typed ?? {}).filter((s) => s === "typed").length;

  return (
    <main className="min-h-screen bg-stone-950 p-8 text-stone-100">
      <header className="mb-6 flex flex-wrap items-center gap-4">
        <div className="text-3xl font-bold tracking-tight">
          Bolo<span className="text-orange-500">.</span> <span className="text-stone-400">backstage</span>
        </div>
        <span className="flex items-center gap-2 rounded-full bg-stone-800 px-3 py-1 text-sm">
          <Phone className="h-4 w-4" /> {call.form_title} · {langName(call.language)} ·{" "}
          {Math.floor(elapsed / 60)}:{String(elapsed % 60).padStart(2, "0")}
        </span>
        {call.llm && (
          <span className="flex items-center gap-2 rounded-full bg-stone-800 px-3 py-1 text-sm">
            <Cpu className="h-4 w-4" /> {call.llm.model}
          </span>
        )}
        <span className="ml-auto text-lg">
          {answered.filter((f) => f.confirmed).length} of {shown.length} confirmed · {typedCount} typed into the
          real form
        </span>
      </header>

      <section className="mb-6 grid grid-cols-5 gap-3 text-center text-sm text-stone-400">
        {STAGES.map(({ key, label, Icon }, i) => (
          <div key={key} className="flex items-center justify-center gap-2">
            <Icon className="h-5 w-5 text-teal-300" /> {label}
            {i === 0 && <span className="text-stone-500">(Whisper)</span>}
            {i === 1 && <span className="text-stone-500">(LLM)</span>}
            {i === 2 && <span className="text-stone-500">(Crustdata)</span>}
            {i === 4 && <span className="text-stone-500">(Chrome)</span>}
          </div>
        ))}
      </section>

      <section className="space-y-3">
        {answered.map((f) => {
          const t = tl[f.id] ?? {};
          const lk = call.lookups?.[f.id];
          const typed = call.typed?.[f.id];
          const done: Record<Stage, boolean> = {
            heard: true,
            understood: true,
            checked: !!lk,
            readback: f.confirmed,
            typed: typed === "typed",
          };
          const ms = t.typed && t.heard ? `${((t.typed - t.heard) / 1000).toFixed(1)} s voice to form` : "";
          return (
            <div key={f.id} className="rounded-xl border border-stone-800 bg-stone-900 p-4">
              <div className="mb-2 flex items-baseline gap-3">
                <span className="text-lg font-semibold">{f.label}</span>
                <span className="text-xl text-teal-200">{f.value}</span>
                {lk?.status === "found" && lk.official && lk.official !== f.value && (
                  <span className="text-sm text-amber-300">Crustdata: {lk.official}</span>
                )}
                <span className="ml-auto text-sm text-stone-500">{ms}</span>
              </div>
              <div className="grid grid-cols-5 gap-3 text-sm">
                {STAGES.map(({ key, Icon }) => (
                  <div
                    key={key}
                    className={`flex items-center gap-2 rounded-lg px-3 py-2 ${
                      done[key] ? "bg-teal-950 text-teal-200" : "bg-stone-800 text-stone-500"
                    }`}
                  >
                    <Icon className="h-4 w-4 shrink-0" />
                    <span className="truncate">
                      {key === "heard" && (t.heard_text ?? "caller's answer")}
                      {key === "understood" && `${f.id.replace(/_/g, " ")} = ${f.value}`}
                      {key === "checked" &&
                        (lk ? (lk.status === "found" ? `official: ${lk.official}` : "no match") : "not needed")}
                      {key === "readback" && (f.confirmed ? "caller said yes" : "waiting for yes")}
                      {key === "typed" && (typed === "typed" ? "in the form" : typed === "failed" ? "not found" : "waiting")}
                    </span>
                  </div>
                ))}
              </div>
            </div>
          );
        })}
      </section>

      <footer className="mt-6 grid grid-cols-2 gap-4 text-lg">
        <div className="rounded-xl bg-stone-900 p-4">
          <div className="text-sm text-amber-300">Caller</div>
          {lastCallerLine ?? "..."}
        </div>
        <div className="rounded-xl bg-stone-900 p-4">
          <div className="flex items-center gap-2 text-sm text-teal-300">
            <Globe className="h-4 w-4" /> Bolo
          </div>
          {lastAgent ?? "..."}
        </div>
      </footer>
    </main>
  );
}
