"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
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
          if (ev.type !== "call_started" && !cs[ev.call_id]) {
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

  const sorted = useMemo(
    () => Object.values(calls).sort((a, b) => b.started_at - a.started_at),
    [calls],
  );

  // Follow mode: show the newest live call (so a judge's call appears on screen by itself).
  const followed = (sorted.find((c) => c.status === "active") ?? sorted[0])?.id ?? null;
  const shown = follow ? followed : selected;
  const call = shown ? calls[shown] : undefined;

  return (
    <div className="flex h-screen flex-col bg-stone-50 text-stone-900">
      <TopBar connected={connected} />
      <div className="flex min-h-0 flex-1">
        <aside className="flex w-72 shrink-0 flex-col border-r border-stone-200 bg-white">
          <div className="flex items-center justify-between px-4 py-3">
            <h2 className="text-sm font-semibold uppercase tracking-wide text-stone-500">Calls</h2>
            <label className="flex items-center gap-1.5 text-xs text-stone-500">
              <input type="checkbox" checked={follow} onChange={(e) => setFollow(e.target.checked)} />
              Follow live
            </label>
          </div>
          <StartTextCall
            onStarted={(id) => {
              setFollow(false);
              setSelected(id);
            }}
          />
          <ul className="min-h-0 flex-1 overflow-y-auto">
            {sorted.map((c) => (
              <li key={c.id}>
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
function TopBar({ connected }: { connected: boolean }) {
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
          <span className="rounded-full bg-orange-600 px-4 py-1.5 font-semibold text-white">
            📞 Call {PHONE}
          </span>
        )}
        <a
          href={VOICE_URL}
          target="_blank"
          rel="noreferrer"
          className="rounded-full border border-stone-300 px-4 py-1.5 font-medium hover:bg-stone-100"
        >
          Talk in browser
        </a>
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
      {status === "active" ? "● live" : status}
    </span>
  );
}

function Empty() {
  return (
    <div className="flex h-full flex-col items-center justify-center gap-3 text-stone-400">
      <div className="text-6xl">📞</div>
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
            <span className="rounded-full bg-sky-100 px-2.5 py-0.5 text-xs font-semibold text-sky-800">
              🗣 {langName(call.language)}
            </span>
            {call.llm && (
              <span
                title={call.llm.failed ? `Switched from ${call.llm.failed}` : call.llm.model}
                className="rounded-full bg-stone-100 px-2.5 py-0.5 text-xs font-semibold text-stone-700"
              >
                🧠 {call.llm.provider}
                {call.llm.failed && <span className="text-amber-700"> (fallback)</span>}
              </span>
            )}
          </div>
        </div>
        <div className="text-right">
          <div className="text-3xl font-bold tabular-nums">
            {done}
            <span className="text-stone-400">/{call.fields.length}</span>
          </div>
          <div className="text-xs text-stone-500">fields confirmed</div>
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
          <FieldRow key={f.id} f={f} flagged={call.flagged.includes(f.id)} />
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
    <li className={`flex items-center justify-between rounded-lg border px-3 py-2 transition-colors duration-500 ${styles}`}>
      <div className="min-w-0">
        <div className="text-xs text-stone-500">{f.label}</div>
        <div className="truncate text-base font-semibold">
          {f.value ?? <span className="font-normal text-stone-300">—</span>}
        </div>
      </div>
      <div className="ml-3 shrink-0 text-right text-xs">
        {state === "confirmed" && <span className="font-semibold text-emerald-700">✓ confirmed</span>}
        {state === "filled" && <span className="font-semibold text-amber-700">reading back…</span>}
        {flagged && <div className="mt-0.5 font-semibold text-red-600">⚠ review</div>}
      </div>
    </li>
  );
}

function Outcome({ call }: { call: Call }) {
  if (call.status === "submitted") {
    return (
      <div className="m-6 mb-0 rounded-xl border border-emerald-300 bg-emerald-50 p-4">
        <div className="text-sm font-semibold text-emerald-800">✅ Form submitted</div>
        <div className="mt-1 font-mono text-2xl font-bold">{call.reference}</div>
        {call.receipt && (
          <div className="mt-3 rounded-lg bg-white p-3 text-sm shadow-sm">
            <div className="text-xs text-stone-500">
              SMS to {call.receipt.to ?? "caller"} {call.receipt.sent ? "· sent" : `· ${call.receipt.reason}`}
            </div>
            <div className="mt-1">{call.receipt.body}</div>
          </div>
        )}
        <a
          className="mt-3 inline-block text-sm font-semibold text-emerald-800 underline"
          href={`${API_URL}/api/calls/${call.id}/pdf`}
          target="_blank"
          rel="noreferrer"
        >
          Open filled PDF →
        </a>
      </div>
    );
  }
  if (call.status === "handoff") {
    return (
      <div className="m-6 mb-0 rounded-xl border border-violet-300 bg-violet-50 p-4 text-sm">
        <div className="font-semibold text-violet-800">👤 Handed to a human officer</div>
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
              body: JSON.stringify({ form_id: "scholarship_v1", channel: "web-text" }),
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
