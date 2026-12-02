"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { QRCodeSVG } from "qrcode.react";
import {
  BadgeCheck,
  BellRing,
  BookOpen,
  Globe,
  Link2,
  Radar,
  CircleHelp,
  Hammer,
  Turtle,
  LayoutGrid,
  RefreshCw,
  Send,
  ShieldCheck,
  IdCard,
  RotateCcw,
  ScanLine,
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
  PhoneIncoming,
  Smartphone,
  Timer,
  Trash2,
  TriangleAlert,
  UserRound,
  Keyboard,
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
  const [missed, setMissed] = useState<{ number: string; at: number; scheduled: boolean; reason?: string } | null>(
    null,
  );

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
        if (ev.type === "missed_call")
          setMissed({ number: ev.number, at: Date.now(), scheduled: ev.scheduled !== false, reason: ev.reason });
        setCalls((cs) => {
          if (!ev.call_id || (ev.type !== "call_started" && ev.type !== "deleted" && !cs[ev.call_id])) {
            // knowledge / openings / form events carry no call
            if (!ev.call_id) return cs;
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

  return { calls, connected, missed };
}

// ---------------------------------------------------------------- page
export default function Dashboard() {
  const { calls, connected, missed } = useCalls();
  const [selected, setSelected] = useState<string | null>(null);
  const [follow, setFollow] = useState(true);
  const [judge, setJudge] = useState(false);
  const [grid, setGrid] = useState(false);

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
      {missed && (
        <MissedCallBanner number={missed.number} scheduled={missed.scheduled} reason={missed.reason} key={missed.at} />
      )}
      <div className="flex min-h-0 flex-1">
        <aside className="flex w-72 shrink-0 flex-col border-r border-stone-200 bg-white">
          <div className="flex items-center justify-between px-4 py-3">
            <div className="flex items-center gap-2">
              <h2 className="text-sm font-semibold uppercase tracking-wide text-stone-500">Calls</h2>
              <button
                onClick={() => setGrid((g) => !g)}
                title="Supervisor view: all live calls"
                className={`rounded p-1 ${grid ? "bg-stone-900 text-white" : "text-stone-500 hover:bg-stone-100"}`}
              >
                <LayoutGrid size={14} />
              </button>
            </div>
            <label className="flex items-center gap-1.5 text-xs text-stone-500">
              <input type="checkbox" checked={follow} onChange={(e) => setFollow(e.target.checked)} />
              Follow live
            </label>
          </div>
          <FormPicker />
          <OlostepPanel />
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
          {grid ? (
            <SupervisorGrid
              calls={sorted}
              onOpen={(id) => {
                setGrid(false);
                setFollow(false);
                setSelected(id);
              }}
            />
          ) : call ? (
            <LiveCall call={call} />
          ) : (
            <Empty />
          )}
        </main>
      </div>
    </div>
  );
}

// ---------------------------------------------------------------- pieces
function TopBar({ connected, onJudge }: { connected: boolean; onJudge: () => void }) {
  const [publicUrl, setPublicUrl] = useState<string | null>(null);
  useEffect(() => {
    api<{ url: string }>("/api/public-url").then((r) => setPublicUrl(r.url)).catch(() => {});
  }, [connected]);
  return (
    <header className="flex items-center justify-between border-b border-stone-200 bg-white px-6 py-3">
      <div className="flex items-baseline gap-3">
        <h1 className="text-2xl font-bold tracking-tight">
          Bolo<span className="text-orange-600">.</span>
        </h1>
        <span className="text-sm text-stone-500">Any form becomes a phone call</span>
        {publicUrl && (
          <span title="Address phones use for ID photo links" className="inline-flex items-center gap-1 text-xs text-stone-400">
            <ScanLine size={12} /> {publicUrl.replace(/^https?:\/\//, "")}
          </span>
        )}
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
    resumed: "bg-sky-100 text-sky-800",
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
            <LanguageBadge language={call.language} ended={call.status !== "active"} />
            {call.org_sources?.length ? (
              <span
                title={Array.from(new Set(call.org_sources)).join("\n")}
                className="inline-flex items-center gap-1 rounded-full bg-teal-100 px-2.5 py-0.5 text-xs font-semibold text-teal-800"
              >
                <BookOpen size={13} /> Answered from website
              </span>
            ) : null}
            {call.web_checks && Object.keys(call.web_checks).length ? (
              <span
                title={Object.entries(call.web_checks)
                  .map(([k, v]) => `${k}: ${v.status}${v.title ? " (" + v.title + ")" : ""}`)
                  .join("\n")}
                className={`inline-flex items-center gap-1 rounded-full px-2.5 py-0.5 text-xs font-semibold ${
                  Object.values(call.web_checks).every((v) => v.status === "found")
                    ? "bg-emerald-100 text-emerald-800"
                    : "bg-amber-100 text-amber-800"
                }`}
              >
                <Globe size={13} /> Checked online
              </span>
            ) : null}
            {call.lookups && Object.values(call.lookups).some((l) => l.status === "found") ? (
              <span
                title={Object.entries(call.lookups)
                  .filter(([, l]) => l.status === "found")
                  .map(([k, l]) => `${k}: ${l.official}`)
                  .join("\n")}
                className="inline-flex items-center gap-1 rounded-full bg-violet-100 px-2.5 py-0.5 text-xs font-semibold text-violet-800"
              >
                <BadgeCheck size={13} /> Checked by Crustdata
              </span>
            ) : null}
            {call.typed && Object.keys(call.typed).length ? (
              <span className="inline-flex items-center gap-1 rounded-full bg-sky-100 px-2.5 py-0.5 text-xs font-semibold text-sky-800">
                <Keyboard size={13} /> {Object.values(call.typed).filter((v) => v === "typed").length} typed into the
                real form
              </span>
            ) : null}
            {call.alerts?.length ? (
              <span
                title={`Staff alerted: ${call.alerts.join(", ")}`}
                className="inline-flex items-center gap-1 rounded-full bg-violet-100 px-2.5 py-0.5 text-xs font-semibold text-violet-800"
              >
                <BellRing size={13} /> Staff alerted
              </span>
            ) : null}
            {call.pace === "simple" && (
              <span
                title="Caller seemed confused: shorter sentences, slower voice"
                className="inline-flex items-center gap-1 rounded-full bg-amber-100 px-2.5 py-0.5 text-xs font-semibold text-amber-800"
              >
                <Turtle size={13} /> Simple mode
              </span>
            )}
            {call.resumed_from && (
              <span className="inline-flex items-center gap-1 rounded-full bg-sky-100 px-2.5 py-0.5 text-xs font-semibold text-sky-800">
                <RotateCcw size={13} /> Resumed from {call.resumed_from}
              </span>
            )}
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
          {call.form_id === "__builder__" ? (
            <BuilderPanel call={call} />
          ) : (
            <>
          <Outcome call={call} />
          <DocumentPanel call={call} />
          <FormPanel call={call} />
            </>
          )}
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
        {call.transcript.map((l, i) =>
          l.role === "officer" ? (
            <div key={i} className="flex justify-center">
              <div className="inline-flex items-center gap-1.5 rounded-full bg-violet-100 px-3 py-1 text-xs font-semibold text-violet-800">
                <ShieldCheck size={13} /> Officer: {l.text}
              </div>
            </div>
          ) : (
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
        ),
        )}
        <div ref={end} />
      </div>
      {call.status === "active" && call.channel === "web-text" && <TypeAsCaller callId={call.id} />}
      {call.status === "active" && <OfficerBox callId={call.id} />}
    </section>
  );
}

function FormPanel({ call }: { call: Call }) {
  return (
    <section className="px-6 py-4">
      <h3 className="mb-3 text-sm font-semibold uppercase tracking-wide text-stone-500">Form</h3>
      <ul className="space-y-2">
        {call.fields.map((f) => (
          <FieldRow
            key={`${f.id}-${f.confirmed}`}
            f={f}
            flagged={call.flagged.includes(f.id)}
            callId={call.status === "active" ? call.id : null}
          />
        ))}
      </ul>
    </section>
  );
}

function FieldRow({ f, flagged, callId = null }: { f: FieldView; flagged: boolean; callId?: string | null }) {
  if (f.visible === false) {
    return (
      <li className="flex items-center justify-between rounded-lg border border-dashed border-stone-200 px-3 py-2 text-stone-400">
        <div>
          <div className="text-xs">{f.label}</div>
          <div className="text-sm italic">Not applicable</div>
        </div>
      </li>
    );
  }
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
        {callId && f.value !== null && (
          <button
            onClick={() =>
              api(`/api/calls/${callId}/officer`, {
                method: "POST",
                body: JSON.stringify({ action: "reverify", field_id: f.id }),
              })
            }
            className="mt-1 inline-flex items-center gap-1 rounded px-1.5 py-0.5 text-violet-700 hover:bg-violet-100"
            title="Officer: ask the caller to confirm this again"
          >
            <RefreshCw size={12} /> Ask again
          </button>
        )}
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
                <span className="flex gap-1">
                  {(call.receipt.channels?.length ? call.receipt.channels : [call.receipt.channel]).map((ch) => (
                    <ChannelBadge key={ch} channel={ch} />
                  ))}
                </span>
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
function LanguageBadge({
  language,
  big = false,
  ended = false,
}: {
  language: string | null;
  big?: boolean;
  ended?: boolean;
}) {
  return (
    <span
      key={language ?? "none"}
      className={`animate-pop inline-flex items-center gap-1.5 rounded-full bg-sky-600 font-bold text-white shadow ${
        big ? "px-6 py-2 text-3xl" : "px-3.5 py-1 text-base"
      }`}
    >
      <Languages size={big ? 28 : 16} /> {language || !ended ? langName(language) : "Language unknown"}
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
          <DocumentPanel call={call} big />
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
  const [activeId, setActiveId] = useState("");
  const load = useCallback(() => {
    api<FormInfo[]>("/api/forms").then(setForms).catch(() => {});
    api<{ form_id: string }>("/api/active-form").then((r) => setActiveId(r.form_id)).catch(() => {});
  }, []);
  useEffect(load, [load]);
  const active = forms.find((f) => f.form_id === activeId);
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
        value={activeId}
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
        <option value="__builder__">New form by voice (builder)</option>
      </select>
      {active && (
        <div className="mt-1.5 flex items-center gap-1.5 text-xs text-stone-500">
          <span className="h-2.5 w-2.5 rounded-full" style={{ background: active.brand.color }} />
          {active.category} · {active.fields} questions
        </div>
      )}
      <LanguagePicker />
    </div>
  );
}

const LINE_LANGUAGES: [string, string][] = [
  ["ask", "Caller chooses (Hindi / Tamil / English)"],
  ["hi", "Hindi"],
  ["ta", "Tamil"],
  ["te", "Telugu"],
  ["ml", "Malayalam"],
  ["en", "English"],
];

function LanguagePicker() {
  const [lang, setLang] = useState("");
  useEffect(() => {
    api<{ language: string }>("/api/active-language").then((r) => setLang(r.language)).catch(() => {});
  }, []);
  return (
    <label className="mt-2 block">
      <span className="mb-1 inline-flex items-center gap-1 text-[11px] font-semibold uppercase tracking-wide text-stone-500">
        <Languages size={12} /> Greeting language
      </span>
      <select
        value={lang}
        onChange={async (e) => {
          const r = await api<{ language: string }>("/api/active-language", {
            method: "PUT",
            body: JSON.stringify({ language: e.target.value }),
          });
          setLang(r.language);
        }}
        className="w-full rounded-md border border-stone-300 bg-white px-2 py-1.5 text-sm"
      >
        {LINE_LANGUAGES.map(([v, label]) => (
          <option key={v} value={v}>
            {label}
          </option>
        ))}
      </select>
    </label>
  );
}

const DOC_NAMES: Record<string, string> = {
  driving_licence: "Driving licence",
  aadhaar: "Aadhaar card",
  pan: "PAN card",
  voter_id: "Voter ID",
  any_photo_id: "Photo ID",
};

function DocumentPanel({ call, big = false }: { call: Call; big?: boolean }) {
  if (!call.doc_link && !call.doc_check) return null;
  const docName = DOC_NAMES[call.doc_check?.doc_type ?? call.doc_link?.doc_type ?? ""] ?? "ID";
  const dark = big;
  if (call.doc_check) {
    const icon = (r: string) =>
      r === "match" ? (
        <CircleCheck size={big ? 22 : 15} className="text-emerald-500" />
      ) : r === "mismatch" ? (
        <TriangleAlert size={big ? 22 : 15} className="text-amber-500" />
      ) : (
        <CircleHelp size={big ? 22 : 15} className="text-stone-400" />
      );
    const label = (fid: string) => call.fields.find((f) => f.id === fid)?.label ?? fid;
    return (
      <div className={`animate-pop rounded-xl p-4 ${dark ? "mb-3 bg-stone-800" : "m-6 mb-0 border border-stone-200 bg-white"}`}>
        <div className={`flex items-center gap-2 font-semibold ${big ? "text-xl" : "text-sm"}`}>
          <IdCard size={big ? 24 : 16} /> {docName} checked
          {call.doc_check.extracted.number_last4 && (
            <span className="font-mono text-stone-400">··{call.doc_check.extracted.number_last4}</span>
          )}
        </div>
        <ul className="mt-2 space-y-1">
          {Object.entries(call.doc_check.result).map(([fid, r]) => (
            <li key={fid} className={`flex items-center justify-between ${big ? "text-lg" : "text-sm"}`}>
              <span className="text-stone-400">{label(fid)}</span>
              <span className="inline-flex items-center gap-1.5 font-semibold capitalize">
                {icon(r)} {r}
              </span>
            </li>
          ))}
        </ul>
      </div>
    );
  }
  const link = call.doc_link!;
  return (
    <div className={`animate-pop rounded-xl p-4 ${dark ? "mb-3 bg-white text-stone-900" : "m-6 mb-0 border border-sky-200 bg-sky-50"}`}>
      <div className={`flex items-center gap-2 font-semibold ${big ? "text-xl" : "text-sm"}`}>
        <ScanLine size={big ? 24 : 16} />
        {call.doc_uploaded ? `Reading ${docName.toLowerCase()}...` : `Scan to send ${docName.toLowerCase()} photo`}
      </div>
      {!call.doc_uploaded && (
        <div className="mt-3 flex items-center gap-4">
          <QRCodeSVG value={link.url} size={big ? 200 : 120} marginSize={1} />
          <div className="min-w-0 text-xs text-stone-500">
            <div>Also sent by SMS. Photo is read, then deleted.</div>
            <div className="mt-1 break-all font-mono">{link.url}</div>
          </div>
        </div>
      )}
    </div>
  );
}

function BuilderPanel({ call }: { call: Call }) {
  const d = call.draft;
  return (
    <section className="px-6 py-4">
      <h3 className="mb-3 inline-flex items-center gap-1.5 text-sm font-semibold uppercase tracking-wide text-stone-500">
        <Hammer size={14} /> Form being built
      </h3>
      {d?.published_form_id && (
        <div className="animate-pop mb-4 rounded-xl border border-emerald-300 bg-emerald-50 p-4">
          <div className="inline-flex items-center gap-1.5 text-sm font-semibold text-emerald-800">
            <BadgeCheck size={16} /> Published. Phone line is ready.
          </div>
          <a
            className="mt-1 block text-sm font-semibold text-emerald-800 underline"
            href={`${API_URL}/api/forms/${d.published_form_id}/pdf`}
            target="_blank"
            rel="noreferrer"
          >
            <FileText size={14} className="mr-1 inline" />
            Open the new form
          </a>
        </div>
      )}
      <div className="rounded-xl border border-stone-200 p-4" style={{ borderTop: `6px solid ${d?.brand_color ?? "#ea580c"}` }}>
        <div className="text-xs uppercase tracking-wide text-stone-500">{d?.organisation || "Organisation"}</div>
        <div className="text-lg font-bold">{d?.title || "Untitled form"}</div>
        <ol className="mt-3 space-y-2">
          {(d?.fields ?? []).map((f, i) => (
            <li key={f.id} className="animate-rise rounded-lg bg-stone-50 px-3 py-2">
              <div className="flex items-center justify-between text-sm">
                <span className="font-semibold">
                  {i + 1}. {f.label}
                </span>
                <span className="rounded bg-stone-200 px-1.5 py-0.5 text-[11px] text-stone-600">{f.type}</span>
              </div>
              {f.options && <div className="mt-0.5 text-xs text-stone-500">{f.options.join(" · ")}</div>}
            </li>
          ))}
          {(d?.fields ?? []).length === 0 && <li className="text-sm text-stone-400">Questions appear here as you speak.</li>}
        </ol>
      </div>
    </section>
  );
}

function OfficerBox({ callId }: { callId: string }) {
  const [text, setText] = useState("");
  return (
    <form
      className="flex gap-2 border-t border-violet-200 bg-violet-50 p-3"
      onSubmit={async (e) => {
        e.preventDefault();
        if (!text.trim()) return;
        await api(`/api/calls/${callId}/officer`, { method: "POST", body: JSON.stringify({ action: "say", text }) });
        setText("");
      }}
    >
      <ShieldCheck size={18} className="mt-2 text-violet-700" />
      <input
        value={text}
        onChange={(e) => setText(e.target.value)}
        placeholder="Officer: message for the agent to pass on (e.g. interview is at 10 tomorrow)"
        className="flex-1 rounded-lg border border-violet-200 bg-white px-3 py-2 text-sm outline-none focus:border-violet-500"
      />
      <button className="inline-flex items-center gap-1 rounded-lg bg-violet-700 px-3 py-2 text-sm font-medium text-white">
        <Send size={14} /> Send
      </button>
    </form>
  );
}

function SupervisorGrid({ calls, onOpen }: { calls: Call[]; onOpen: (id: string) => void }) {
  const live = calls.filter((c) => c.status === "active");
  return (
    <div className="h-full overflow-y-auto p-6">
      <h2 className="mb-4 inline-flex items-center gap-2 text-lg font-bold">
        <LayoutGrid size={20} /> Live calls ({live.length})
      </h2>
      {live.length === 0 && <p className="text-stone-400">No live calls right now.</p>}
      <div className="grid grid-cols-1 gap-4 md:grid-cols-2 xl:grid-cols-3">
        {live.map((c) => {
          const done = c.fields.filter((f) => f.confirmed).length;
          return (
            <button
              key={c.id}
              onClick={() => onOpen(c.id)}
              className="rounded-xl border border-stone-200 bg-white p-4 text-left shadow-sm hover:border-orange-400"
            >
              <div className="flex items-center justify-between">
                <span className="font-mono text-sm font-semibold">{c.id}</span>
                <span className="text-sm tabular-nums text-stone-500">
                  <CallTimer call={c} />
                </span>
              </div>
              <div className="mt-1 truncate text-xs text-stone-500">{c.form_title}</div>
              <div className="mt-2 flex items-center gap-2 text-xs">
                <span className="rounded-full bg-sky-100 px-2 py-0.5 font-semibold text-sky-800">{langName(c.language)}</span>
                {c.flagged.length > 0 && (
                  <span className="inline-flex items-center gap-1 rounded-full bg-red-100 px-2 py-0.5 font-semibold text-red-700">
                    <TriangleAlert size={12} /> {c.flagged.length} to review
                  </span>
                )}
              </div>
              <div className="mt-3 h-1.5 rounded-full bg-stone-200">
                <div className="h-full rounded-full bg-emerald-500" style={{ width: `${(100 * done) / Math.max(1, c.fields.length)}%` }} />
              </div>
            </button>
          );
        })}
      </div>
    </div>
  );
}

function MissedCallBanner({ number, scheduled, reason }: { number: string; scheduled: boolean; reason?: string }) {
  const [show, setShow] = useState(true);
  useEffect(() => {
    const t = setTimeout(() => setShow(false), 15000);
    return () => clearTimeout(t);
  }, []);
  if (!show) return null;
  return (
    <div
      className={`animate-rise flex items-center justify-center gap-2 py-2 text-sm font-semibold text-white ${
        scheduled ? "bg-sky-600" : "bg-amber-600"
      }`}
    >
      <PhoneIncoming size={16} /> Missed call from {number}.{" "}
      {scheduled ? "Calling back now, free for the caller." : `Not calling back: ${reason ?? "unknown reason"}`}
    </div>
  );
}

const plural = (n: number, word: string) => `${n} ${word}${n === 1 ? "" : "s"}`;

type OlostepStatus = {
  configured: boolean;
  credits_used: number;
  requests_made: number;
  keys: number;
  keys_usable: number;
  active_key: number;
};

function OlostepPanel() {
  const [status, setStatus] = useState<OlostepStatus | null>(null);
  const [activeId, setActiveId] = useState("");
  const [kbInfo, setKbInfo] = useState<{ pages: number; passages: number } | null>(null);
  const [url, setUrl] = useState("");
  const [watchUrl, setWatchUrl] = useState("");
  const [msg, setMsg] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [target, setTarget] = useState<{ kind: string; allow_submit: boolean } | null>(null);

  const refresh = useCallback(() => {
    api<OlostepStatus>("/api/olostep").then(setStatus).catch(() => {});
    api<{ form_id: string }>("/api/active-form")
      .then((a) => {
        setActiveId(a.form_id);
        if (!a.form_id.startsWith("__"))
          api<{ target?: { kind: string; allow_submit: boolean } | null }>(`/api/forms/${a.form_id}`)
            .then((f) => setTarget(f.target ?? null))
            .catch(() => setTarget(null));
        if (!a.form_id.startsWith("__"))
          api<{ pages: number; passages: number }>(`/api/forms/${a.form_id}/knowledge`).then(setKbInfo);
      })
      .catch(() => {});
  }, []);
  useEffect(refresh, [refresh]);

  const run = async (label: string, fn: () => Promise<string>) => {
    setBusy(true);
    setMsg(`${label}...`);
    try {
      setMsg(await fn());
    } catch (e) {
      setMsg(String(e).replace(/^Error: \d+ /, "").slice(0, 160));
    } finally {
      setBusy(false);
      refresh();
    }
  };

  return (
    <div className="mx-4 mb-3 rounded-lg border border-teal-200 bg-teal-50/40 p-3 text-sm">
      <div className="mb-2 flex items-center justify-between">
        <span className="inline-flex items-center gap-1 text-[11px] font-semibold uppercase tracking-wide text-teal-800">
          <Globe size={12} /> Olostep
        </span>
        <span className="text-[11px] text-stone-500">
          {status?.configured
            ? `${status.requests_made} requests · key ${status.active_key} of ${status.keys}` +
              (status.keys_usable < status.keys ? ` (${status.keys - status.keys_usable} spent)` : "")
            : "API key missing"}
        </span>
      </div>
      <form
        className="flex gap-1"
        onSubmit={(e) => {
          e.preventDefault();
          run("Reading the page", async () => {
            const r = await api<{ title: string; fields: string[]; typing?: boolean; skipped?: string[] }>(
              "/api/forms/from-url",
              { method: "POST", body: JSON.stringify({ url }) },
            );
            setUrl("");
            if (r.typing)
              return (
                `Phone line ready: ${r.title} (${r.fields.length} questions). Answers will be typed into the real form` +
                (r.skipped?.length ? `; left for the applicant: ${r.skipped.join(", ")}` : "") +
                ". Submit is off."
              );
            return `Phone line ready: ${r.title} (${r.fields.length} questions)`;
          });
        }}
      >
        <input
          value={url}
          onChange={(e) => setUrl(e.target.value)}
          placeholder="Paste a Tally / Google form or careers page"
          className="min-w-0 flex-1 rounded-md border border-stone-300 bg-white px-2 py-1 text-xs"
        />
        <button
          disabled={busy || !url}
          title="Create a phone form from this page"
          className="inline-flex items-center gap-1 rounded-md bg-teal-700 px-2 py-1 text-xs font-medium text-white disabled:opacity-50"
        >
          <Link2 size={12} /> Create
        </button>
      </form>
      {target ? (
        <label className="mt-2 flex items-center gap-2 text-xs text-stone-600">
          <input
            type="checkbox"
            checked={target.allow_submit}
            onChange={(e) =>
              run("Saving", async () => {
                await api(`/api/forms/${activeId}/target`, {
                  method: "PUT",
                  body: JSON.stringify({ allow_submit: e.target.checked }),
                });
                return e.target.checked
                  ? "Bolo will press Submit on this form at the end of a call."
                  : "Submit is off: Bolo fills the form and stops.";
              })
            }
          />
          <Keyboard size={12} /> Live typing into the {target.kind === "google" ? "Google" : "Tally"} form. Let Bolo
          press Submit (only forms you own)
        </label>
      ) : null}
      <div className="mt-1 text-[10px] text-stone-400">Only use pages your organisation owns or may use.</div>
      {activeId && !activeId.startsWith("__") && (
        <div className="mt-2 flex items-center justify-between gap-2">
          <span className="text-xs text-stone-600">
            <BookOpen size={12} className="mr-1 inline" />
            {kbInfo?.pages ? `${plural(kbInfo.pages, "page")}, ${plural(kbInfo.passages, "fact")}` : "No website knowledge"}
          </span>
          <button
            disabled={busy}
            onClick={() =>
              run("Learning from website", async () => {
                const r = await api<{ pages: number; passages: number }>(`/api/forms/${activeId}/learn`, {
                  method: "POST",
                  body: JSON.stringify(url ? { urls: [url] } : {}),
                });
                return `Learned ${plural(r.passages, "fact")} from ${plural(r.pages, "page")}`;
              })
            }
            className="rounded-md border border-teal-300 px-2 py-0.5 text-xs text-teal-800 hover:bg-teal-100 disabled:opacity-50"
          >
            Learn
          </button>
        </div>
      )}
      {activeId && !activeId.startsWith("__") && (
        <form
          className="mt-2 flex gap-1"
          onSubmit={(e) => {
            e.preventDefault();
            run("Checking openings", async () => {
              if (watchUrl)
                await api(`/api/forms/${activeId}/watch`, { method: "PUT", body: JSON.stringify({ url: watchUrl }) });
              const r = await api<{ new: number; alerts: number }>(`/api/forms/${activeId}/watch/check`, {
                method: "POST",
              });
              return `${r.new} new openings, ${r.alerts} applicants alerted`;
            });
          }}
        >
          <input
            value={watchUrl}
            onChange={(e) => setWatchUrl(e.target.value)}
            placeholder="Openings page to watch (optional)"
            className="min-w-0 flex-1 rounded-md border border-stone-300 bg-white px-2 py-1 text-xs"
          />
          <button
            disabled={busy}
            title="Check for new openings now"
            className="inline-flex items-center gap-1 rounded-md border border-teal-300 px-2 py-1 text-xs text-teal-800 hover:bg-teal-100 disabled:opacity-50"
          >
            <Radar size={12} /> Check
          </button>
        </form>
      )}
      {msg && <div className="mt-2 text-xs text-stone-700">{msg}</div>}
    </div>
  );
}
