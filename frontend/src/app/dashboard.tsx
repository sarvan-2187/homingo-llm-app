"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  BadgeCheck,
  CircleCheck,
  Cpu,
  FileText,
  Languages,
  Maximize2,
  MessageCircle,
  MessageSquareText,
  Mic,
  Monitor,
  Phone,
  PhoneCall,
  Smartphone,
  Timer,
  Trash2,
  TriangleAlert,
  UserRound,
} from "lucide-react";
import {
  API_URL,
  WS_URL,
  api,
  applyEvent,
  langName,
  streamText,
  type BoloEvent,
  type Call,
  type Calls,
  type FieldView,
} from "@/lib/bolo";

const PHONE = process.env.NEXT_PUBLIC_BOLO_PHONE ?? "";
const VOICE_URL = process.env.NEXT_PUBLIC_BOLO_VOICE_URL ?? "http://localhost:7860";

// ---------------------------------------------------------------- data hook
function useCalls() {
  const [calls, setCalls] = useState<Calls>({});
  const [connected, setConnected] = useState(false);

  const fetchCall = useCallback(async (id: string) => {
    try {
      const snap = await api<Call>(`/api/calls/${id}`);
      setCalls((cs) => ({ ...cs, [id]: { ...cs[id], ...snap } }));
    } catch {
      /* call may not exist yet */
    }
  }, []);

  useEffect(() => {
    api<Call[]>("/api/calls")
      .then((list) => setCalls(Object.fromEntries(list.map((c) => [c.id, c]))))
      .catch(() => {});

    let ws: WebSocket | null = null;
    let retry: ReturnType<typeof setTimeout>;
    let stopped = false;
    const connect = () => {
      ws = new WebSocket(WS_URL);
      ws.onopen = () => setConnected(true);
      ws.onclose = () => {
        setConnected(false);
        if (!stopped) retry = setTimeout(connect, 1500);
      };
      ws.onmessage = (m) => {
        const ev = JSON.parse(m.data) as BoloEvent;
        setCalls((cs) => {
          if (ev.type !== "call_started" && ev.type !== "deleted" && ev.type !== "active_form" && !cs[ev.call_id]) {
            fetchCall(ev.call_id);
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
  }, [fetchCall]);

  return { calls, connected };
}

// ---------------------------------------------------------------- page
export default function Dashboard() {
  const { calls, connected } = useCalls();
  const [selected, setSelected] = useState<string | null>(null);
  const [follow, setFollow] = useState(true);
  const [judge, setJudge] = useState(false);

  // Esc or leaving browser fullscreen exits judge mode.
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && setJudge(false);
    const onFs = () => !document.fullscreenElement && setJudge(false);
    window.addEventListener("keydown", onKey);
    document.addEventListener("fullscreenchange", onFs);
    return () => {
      window.removeEventListener("keydown", onKey);
      document.removeEventListener("fullscreenchange", onFs);
    };
  }, []);

  const enterJudge = () => {
    setFollow(true);
    setJudge(true);
    document.documentElement.requestFullscreen?.().catch(() => {});
  };

  const sorted = useMemo(
    () => Object.values(calls).sort((a, b) => b.started_at - a.started_at),
    [calls],
  );

  // Follow mode: show the newest live call (so a judge's call appears on screen by itself).
  const followed = sorted[0]?.id ?? null; // newest call, live or just finished
  const shown = follow ? followed : selected;
  const call = shown ? calls[shown] : undefined;

  if (judge) return <JudgeView call={call} />;

  return (
    <div className="flex h-screen flex-col bg-stone-50 text-stone-900">
      <TopBar connected={connected} onJudge={enterJudge} />
      <div className="flex min-h-0 flex-1">
        <aside className="flex w-72 shrink-0 flex-col border-r border-stone-200 bg-white">
          <div className="flex items-center justify-between px-4 py-3">
            <h2 className="text-sm font-semibold uppercase tracking-wide text-stone-500">Calls</h2>
            <label className="flex items-center gap-1.5 text-xs text-stone-500">
              <input type="checkbox" checked={follow} onChange={(e) => setFollow(e.target.checked)} />
              Follow live
            </label>
          </div>
          <FormPicker />
          <StartTextCall
            onStarted={(id) => {
              setFollow(false);
              setSelected(id);
            }}
          />
          <ul className="min-h-0 flex-1 overflow-y-auto">
            {sorted.map((c) => (
              <li key={c.id} className="group relative">
                <DeleteCallButton id={c.id} />
                <button
                  onClick={() => {
                    setFollow(false);
                    setSelected(c.id);
                  }}
                  className={`w-full border-l-4 px-4 py-3 text-left hover:bg-stone-50 ${
                    c.id === shown ? "border-orange-600 bg-orange-50" : "border-transparent"
                  }`}
                >
                  <div className="flex items-center justify-between">
                    <span className="font-mono text-sm">{c.id}</span>
                    <StatusPill status={c.status} />
                  </div>
                  <div className="mt-1 text-xs text-stone-500">
                    {c.form_title} · {langName(c.language)} · {c.channel}
                  </div>
                  <div className="mt-0.5 text-xs text-stone-400">
                    {new Date(c.started_at * 1000).toLocaleTimeString()} ·{" "}
                    {c.fields.filter((f) => f.confirmed).length}/{c.fields.length} confirmed
                  </div>
                </button>
              </li>
            ))}
            {sorted.length === 0 && (
              <li className="px-4 py-6 text-sm text-stone-400">No calls yet. Call the number to start.</li>
            )}
          </ul>
        </aside>
        <main className="min-w-0 flex-1 overflow-hidden">
          {call ? <LiveCall call={call} /> : <Empty />}
        </main>
      </div>
    </div>
  );
}

// ---------------------------------------------------------------- pieces
function TopBar({ connected, onJudge }: { connected: boolean; onJudge: () => void }) {
  return (
    <header className="flex items-center justify-between border-b border-stone-200 bg-white px-6 py-3">
      <div className="flex items-baseline gap-3">
        <h1 className="text-2xl font-bold tracking-tight">
          Bolo<span className="text-orange-600">.</span>
        </h1>
        <span className="text-sm text-stone-500">Any form becomes a phone call</span>
      </div>
      <div className="flex items-center gap-4 text-sm">
        {PHONE && (
          <span className="inline-flex items-center gap-1.5 rounded-full bg-orange-600 px-4 py-1.5 font-semibold text-white">
            <PhoneCall size={16} /> Call {PHONE}
          </span>
        )}
        <a
          href={VOICE_URL}
          target="_blank"
          rel="noreferrer"
          className="inline-flex items-center gap-1.5 rounded-full border border-stone-300 px-4 py-1.5 font-medium hover:bg-stone-100"
        >
          <Mic size={16} /> Talk in browser
        </a>
        <button
          onClick={onJudge}
          className="inline-flex items-center gap-1.5 rounded-full bg-stone-900 px-4 py-1.5 font-medium text-white hover:bg-stone-700"
        >
          <Maximize2 size={16} /> Judge mode
        </button>
        <span className={`flex items-center gap-1.5 ${connected ? "text-emerald-700" : "text-red-600"}`}>
          <span className={`h-2 w-2 rounded-full ${connected ? "bg-emerald-500" : "bg-red-500"}`} />
          {connected ? "Live" : "Offline"}
        </span>
      </div>
    </header>
  );
}

function StatusPill({ status }: { status: Call["status"] }) {
  const styles: Record<Call["status"], string> = {
    active: "bg-orange-100 text-orange-800",
    submitted: "bg-emerald-100 text-emerald-800",
    handoff: "bg-violet-100 text-violet-800",
    ended: "bg-stone-200 text-stone-600",
  };
  return (
    <span className={`rounded-full px-2 py-0.5 text-[11px] font-semibold ${styles[status]}`}>
      {status === "active" ? "live" : status}
    </span>
  );
}

function Empty() {
  return (
    <div className="flex h-full flex-col items-center justify-center gap-3 text-stone-400">
      <Phone size={56} strokeWidth={1.5} />
      <p className="text-lg">Waiting for a call…</p>
      {PHONE && <p className="text-3xl font-bold text-stone-700">{PHONE}</p>}
    </div>
  );
}

function LiveCall({ call }: { call: Call }) {
  const done = call.fields.filter((f) => f.confirmed).length;
  return (
    <div className="flex h-full flex-col">
      <div className="flex items-center justify-between border-b border-stone-200 bg-white px-6 py-4">
        <div>
          <div className="text-xs uppercase tracking-wide text-stone-500">{call.form_title}</div>
          <div className="mt-0.5 flex items-center gap-3">
            <span className="font-mono text-lg font-semibold">Call {call.id}</span>
            <StatusPill status={call.status} />
            <LanguageBadge language={call.language} />
            {call.llm && (
              <span
                title={call.llm.failed ? `Switched from ${call.llm.failed}` : call.llm.model}
                className="inline-flex items-center gap-1 rounded-full bg-stone-100 px-2.5 py-0.5 text-xs font-semibold text-stone-700"
              >
                <Cpu size={13} /> {call.llm.provider}
                {call.llm.failed && <span className="text-amber-700"> (fallback)</span>}
              </span>
            )}
          </div>
        </div>
        <div className="flex items-center gap-8 text-right">
          <div>
            <div className="text-3xl font-bold tabular-nums">
              <CallTimer call={call} />
            </div>
            <div className="text-xs text-stone-500">call time</div>
          </div>
          <div>
          <div className="text-3xl font-bold tabular-nums">
            {done}
            <span className="text-stone-400">/{call.fields.length}</span>
          </div>
          <div className="text-xs text-stone-500">fields confirmed</div>
          </div>
        </div>
      </div>
      <div className="h-1.5 bg-stone-200">
        <div
          className="h-full bg-emerald-500 transition-all duration-500"
          style={{ width: `${(100 * done) / Math.max(1, call.fields.length)}%` }}
        />
      </div>
      <div className="grid min-h-0 flex-1 grid-cols-1 gap-0 lg:grid-cols-2">
        <Transcript call={call} />
        <div className="flex min-h-0 flex-col overflow-y-auto border-l border-stone-200 bg-white">
          <Outcome call={call} />
          <FormPanel call={call} />
        </div>
      </div>
    </div>
  );
}

function Transcript({ call }: { call: Call }) {
  const end = useRef<HTMLDivElement>(null);
  useEffect(() => {
    end.current?.scrollIntoView({ behavior: "smooth" });
  }, [call.transcript.length]);
  return (
    <section className="flex min-h-0 flex-col">
      <h3 className="px-6 pt-4 text-sm font-semibold uppercase tracking-wide text-stone-500">Conversation</h3>
      <div className="min-h-0 flex-1 space-y-3 overflow-y-auto px-6 py-4">
        {call.transcript.length === 0 && <p className="text-stone-400">Listening…</p>}
        {call.transcript.map((l, i) => (
          <div key={i} className={`flex ${l.role === "caller" ? "justify-start" : "justify-end"}`}>
            <div
              className={`max-w-[85%] rounded-2xl px-4 py-2.5 shadow-sm ${
                l.role === "caller" ? "bg-white" : "bg-orange-600 text-white"
              }`}
            >
              <div className="text-[11px] font-semibold uppercase opacity-60">
                {l.role === "caller" ? "Caller" : "Bolo"}
              </div>
              <div className="text-lg leading-snug">{l.text}</div>
              {l.english && l.english !== l.text && (
                <div className={`mt-1 text-sm italic ${l.role === "caller" ? "text-stone-500" : "text-orange-100"}`}>
                  {l.english}
                </div>
              )}
            </div>
          </div>
        ))}
        <div ref={end} />
      </div>
      {call.status === "active" && call.channel === "web-text" && <TypeAsCaller callId={call.id} />}
    </section>
  );
}

function FormPanel({ call }: { call: Call }) {
  return (
    <section className="px-6 py-4">
      <h3 className="mb-3 text-sm font-semibold uppercase tracking-wide text-stone-500">Form</h3>
      <ul className="space-y-2">
        {call.fields.map((f) => (
          <FieldRow key={`${f.id}-${f.confirmed}`} f={f} flagged={call.flagged.includes(f.id)} />
        ))}
      </ul>
    </section>
  );
}

function FieldRow({ f, flagged }: { f: FieldView; flagged: boolean }) {
  const state = f.confirmed ? "confirmed" : f.value ? "filled" : "empty";
  const styles = {
    confirmed: "border-emerald-300 bg-emerald-50",
    filled: "border-amber-300 bg-amber-50",
    empty: "border-stone-200 bg-stone-50",
  }[state];
  return (
    <li
      className={`flex items-center justify-between rounded-lg border px-3 py-2 transition-colors duration-500 ${styles} ${
        state === "confirmed" ? "animate-confirm" : ""
      }`}
    >
      <div className="min-w-0">
        <div className="text-xs text-stone-500">{f.label}</div>
        <div className="truncate text-base font-semibold">
          {f.value ?? <span className="font-normal text-stone-300">—</span>}
        </div>
      </div>
      <div className="ml-3 shrink-0 text-right text-xs">
        {state === "confirmed" && <span className="inline-flex items-center gap-1 font-semibold text-emerald-700">
            <CircleCheck size={14} /> Confirmed
          </span>}
        {state === "filled" && <span className="font-semibold text-amber-700">reading back…</span>}
        {flagged && <div className="mt-0.5 inline-flex items-center gap-1 font-semibold text-red-600">
            <TriangleAlert size={14} /> Needs review
          </div>}
      </div>
    </li>
  );
}

function Outcome({ call }: { call: Call }) {
  if (call.status === "submitted") {
    return (
      <div className="m-6 mb-0 rounded-xl border border-emerald-300 bg-emerald-50 p-4">
        <div className="inline-flex items-center gap-1.5 text-sm font-semibold text-emerald-800">
          <BadgeCheck size={16} /> Form submitted
        </div>
        <div className="mt-1 font-mono text-2xl font-bold">{call.reference}</div>
        {call.receipt && (
          <div className="mt-3 rounded-lg bg-white p-3 text-sm shadow-sm">
            <div className="flex items-center justify-between text-xs text-stone-500">
              <span>
                Receipt to {call.receipt.to ?? "caller"}{" "}
                {call.receipt.sent ? "· delivered" : `· ${call.receipt.reason}`}
              </span>
              {call.receipt.channel && (
                <ChannelBadge channel={call.receipt.channel} />
              )}
            </div>
            {call.receipt.attempts?.some((a) => !a.ok) && (
              <div className="mt-1 text-[11px] text-amber-700">
                Fell back after: {call.receipt.attempts.filter((a) => !a.ok).map((a) => a.channel).join(", ")}
              </div>
            )}
            <div className="mt-1">{call.receipt.body}</div>
          </div>
        )}
        <a
          className="mt-3 inline-block text-sm font-semibold text-emerald-800 underline"
          href={`${API_URL}/api/calls/${call.id}/pdf`}
          target="_blank"
          rel="noreferrer"
        >
          <FileText size={14} className="mr-1 inline" />
          Open filled PDF
        </a>
      </div>
    );
  }
  if (call.status === "handoff") {
    return (
      <div className="m-6 mb-0 rounded-xl border border-violet-300 bg-violet-50 p-4 text-sm">
        <div className="inline-flex items-center gap-1.5 font-semibold text-violet-800">
          <UserRound size={16} /> Handed to a human officer
        </div>
        <div className="mt-1 text-stone-700">{call.handoff_reason}</div>
      </div>
    );
  }
  if (call.error) {
    return <div className="m-6 mb-0 rounded-xl bg-red-50 p-3 text-sm text-red-700">{call.error}</div>;
  }
  return null;
}

// ---------------------------------------------------------------- text test mode
function StartTextCall({ onStarted }: { onStarted: (id: string) => void }) {
  const [busy, setBusy] = useState(false);
  return (
    <div className="px-4 pb-3">
      <button
        disabled={busy}
        onClick={async () => {
          setBusy(true);
          try {
            const { call_id } = await api<{ call_id: string }>("/api/calls", {
              method: "POST",
              body: JSON.stringify({ channel: "web-text" }), // uses the active form
            });
            onStarted(call_id);
            await streamText(`/api/calls/${call_id}/greet`, undefined, () => {});
          } finally {
            setBusy(false);
          }
        }}
        className="w-full rounded-lg border border-dashed border-stone-300 px-3 py-2 text-sm text-stone-600 hover:bg-stone-50 disabled:opacity-50"
      >
        {busy ? "Starting…" : "+ Test call (type as caller)"}
      </button>
    </div>
  );
}

function TypeAsCaller({ callId }: { callId: string }) {
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  return (
    <form
      className="flex gap-2 border-t border-stone-200 bg-white p-3"
      onSubmit={async (e) => {
        e.preventDefault();
        const said = text.trim();
        if (!said) return;
        setText("");
        setBusy(true);
        try {
          await streamText(`/api/calls/${callId}/turn`, { text: said }, () => {});
        } finally {
          setBusy(false);
        }
      }}
    >
      <input
        value={text}
        onChange={(e) => setText(e.target.value)}
        placeholder="Type what the caller says (any language)…"
        className="flex-1 rounded-lg border border-stone-300 px-3 py-2 outline-none focus:border-orange-500"
      />
      <button
        disabled={busy}
        className="rounded-lg bg-stone-900 px-4 py-2 font-medium text-white disabled:opacity-50"
      >
        {busy ? "…" : "Say"}
      </button>
    </form>
  );
}

// ---------------------------------------------------------------- wow layer
function LanguageBadge({ language, big = false }: { language: string | null; big?: boolean }) {
  return (
    <span
      key={language ?? "none"}
      className={`animate-pop inline-flex items-center gap-1.5 rounded-full bg-sky-600 font-bold text-white shadow ${
        big ? "px-6 py-2 text-3xl" : "px-3.5 py-1 text-base"
      }`}
    >
      <Languages size={big ? 28 : 16} /> {langName(language)}
    </span>
  );
}

function useNow(active: boolean) {
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    if (!active) return;
    const t = setInterval(() => setNow(Date.now()), 1000);
    return () => clearInterval(t);
  }, [active]);
  return now;
}

function CallTimer({ call }: { call: Call }) {
  const live = call.status === "active";
  const now = useNow(live);
  const lastTs = call.transcript.length ? call.transcript[call.transcript.length - 1].ts * 1000 : now;
  const end = call.ended_at ? call.ended_at * 1000 : live ? now : lastTs; // stop at the last line once done
  const s = Math.max(0, Math.floor((end - call.started_at * 1000) / 1000));
  return (
    <span>
      {Math.floor(s / 60)}:{String(s % 60).padStart(2, "0")}
    </span>
  );
}

function JudgeView({ call }: { call: Call | undefined }) {
  if (!call) {
    return (
      <div className="flex h-screen flex-col items-center justify-center gap-6 bg-stone-950 text-white">
        <PhoneCall size={88} strokeWidth={1.25} className="text-orange-500" />
        <div className="text-3xl text-stone-400">Call Bolo in any language</div>
        {PHONE && <div className="text-7xl font-bold tracking-tight text-orange-500">{PHONE}</div>}
        <div className="text-xl text-stone-500">Press Esc to exit</div>
      </div>
    );
  }
  const done = call.fields.filter((f) => f.confirmed).length;
  const last = call.transcript.slice(-2);
  return (
    <div className="flex h-screen flex-col bg-stone-950 p-8 text-white">
      <div className="flex items-center justify-between">
        <div className="flex items-center gap-5">
          <span className="text-4xl font-bold">
            Bolo<span className="text-orange-500">.</span>
          </span>
          <LanguageBadge language={call.language} big />
          {call.llm?.failed && (
            <span className="inline-flex items-center gap-2 rounded-full bg-amber-500/20 px-4 py-1.5 text-lg text-amber-300">
              <Cpu size={20} /> AI switched to {call.llm.provider}
            </span>
          )}
        </div>
        <div className="flex items-center gap-10 text-right">
          {PHONE && <div className="inline-flex items-center gap-3 text-3xl font-semibold text-orange-500">
              <PhoneCall size={30} /> {PHONE}
            </div>}
          <div className="inline-flex items-center gap-3 text-5xl font-bold tabular-nums">
            <Timer size={40} className="text-stone-500" />
            <CallTimer call={call} />
          </div>
        </div>
      </div>

      <div className="mt-6 h-3 overflow-hidden rounded-full bg-stone-800">
        <div
          className="h-full bg-emerald-500 transition-all duration-700"
          style={{ width: `${(100 * done) / Math.max(1, call.fields.length)}%` }}
        />
      </div>

      <div className="mt-8 grid min-h-0 flex-1 grid-cols-5 gap-10">
        <div className="col-span-3 flex flex-col justify-end gap-6">
          {last.map((l, i) => (
            <div key={`${call.transcript.length}-${i}`} className="animate-rise">
              <div className={`text-lg font-semibold uppercase ${l.role === "caller" ? "text-sky-400" : "text-orange-400"}`}>
                {l.role === "caller" ? "Caller" : "Bolo"}
              </div>
              <div className="text-4xl leading-snug">{l.text}</div>
              {l.english && l.english !== l.text && (
                <div className="mt-1 text-2xl italic text-stone-400">{l.english}</div>
              )}
            </div>
          ))}
        </div>
        <div className="col-span-2 flex flex-col gap-2 overflow-y-auto">
          {call.status === "submitted" && (
            <div className="animate-pop mb-3 rounded-2xl bg-emerald-600 p-5">
              <div className="inline-flex items-center gap-2 text-xl">
                <BadgeCheck size={24} /> Submitted · receipt sent
              </div>
              <div className="font-mono text-4xl font-bold">{call.reference}</div>
            </div>
          )}
          {call.fields.map((f) => (
            <div
              key={`${f.id}-${f.confirmed}`}
              className={`flex items-center justify-between rounded-xl px-4 py-2.5 ${
                f.confirmed ? "animate-confirm bg-emerald-600/25" : f.value ? "bg-amber-500/20" : "bg-stone-800/60"
              }`}
            >
              <span className="text-lg text-stone-300">{f.label}</span>
              <span className="text-2xl font-semibold">
                {f.value ?? <span className="text-stone-600">—</span>}
                {f.confirmed && <CircleCheck size={22} className="ml-2 inline text-emerald-400" />}
              </span>
            </div>
          ))}
        </div>
      </div>
    </div>
  );
}

function ChannelBadge({ channel }: { channel: string }) {
  const map: Record<string, { icon: typeof Phone; label: string }> = {
    android: { icon: Smartphone, label: "SMS (own SIM)" },
    whatsapp: { icon: MessageCircle, label: "WhatsApp" },
    twilio: { icon: MessageSquareText, label: "SMS" },
    log: { icon: Monitor, label: "Demo (not sent)" },
  };
  const { icon: Icon, label } = map[channel] ?? { icon: MessageSquareText, label: channel };
  return (
    <span className="inline-flex items-center gap-1 rounded-full bg-stone-100 px-2 py-0.5 font-semibold text-stone-700">
      <Icon size={13} /> {label}
    </span>
  );
}

function DeleteCallButton({ id }: { id: string }) {
  const [armed, setArmed] = useState(false);
  useEffect(() => {
    if (!armed) return;
    const t = setTimeout(() => setArmed(false), 3000);
    return () => clearTimeout(t);
  }, [armed]);
  return (
    <button
      title="Delete this call"
      onClick={async (e) => {
        e.stopPropagation();
        if (!armed) return setArmed(true);
        await fetch(`${API_URL}/api/calls/${id}`, { method: "DELETE" });
      }}
      className={`absolute bottom-2 right-3 z-10 inline-flex items-center gap-1 rounded-md px-1.5 py-1 text-xs font-medium transition ${
        armed
          ? "bg-red-600 text-white opacity-100"
          : "text-stone-400 opacity-0 hover:bg-red-50 hover:text-red-600 group-hover:opacity-100"
      }`}
    >
      <Trash2 size={14} /> {armed ? "Confirm" : ""}
    </button>
  );
}

type FormInfo = {
  form_id: string;
  title: string;
  organisation: string;
  category: string;
  brand: { name: string; color: string; tagline: string };
  fields: number;
  active: boolean;
};

function FormPicker() {
  const [forms, setForms] = useState<FormInfo[]>([]);
  const load = useCallback(() => {
    api<FormInfo[]>("/api/forms").then(setForms).catch(() => {});
  }, []);
  useEffect(load, [load]);
  const active = forms.find((f) => f.active);
  return (
    <div className="mx-4 mb-3 rounded-lg border border-stone-200 p-3">
      <div className="mb-1.5 flex items-center justify-between text-[11px] font-semibold uppercase tracking-wide text-stone-500">
        <span className="inline-flex items-center gap-1">
          <PhoneCall size={12} /> Phone line form
        </span>
        {active && (
          <a
            href={`${API_URL}/api/forms/${active.form_id}/pdf`}
            target="_blank"
            rel="noreferrer"
            className="inline-flex items-center gap-1 normal-case text-stone-500 hover:text-stone-900"
          >
            <FileText size={12} /> Template
          </a>
        )}
      </div>
      <select
        value={active?.form_id ?? ""}
        onChange={async (e) => {
          await api("/api/active-form", { method: "PUT", body: JSON.stringify({ form_id: e.target.value }) });
          load();
        }}
        className="w-full rounded-md border border-stone-300 bg-white px-2 py-1.5 text-sm"
      >
        {forms.map((f) => (
          <option key={f.form_id} value={f.form_id}>
            {f.brand.name} · {f.title}
          </option>
        ))}
      </select>
      {active && (
        <div className="mt-1.5 flex items-center gap-1.5 text-xs text-stone-500">
          <span className="h-2.5 w-2.5 rounded-full" style={{ background: active.brand.color }} />
          {active.category} · {active.fields} questions
        </div>
      )}
    </div>
  );
}
