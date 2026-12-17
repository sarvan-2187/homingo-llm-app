"use client";

import { useCallback, useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import LineSettings from "./LineSettings";
import { QRCodeSVG } from "qrcode.react";
import {
  BadgeCheck,
  BellRing,
  BookOpen,
  Globe,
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
  Lock,
  Copy,
  Eye,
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
  Settings2,
  LogOut,
  Ban,
  ClipboardCheck,
} from "lucide-react";
import { isStaff, logout, useSession, type Session } from "@/lib/auth";
import {
  API_URL,
  ApiError,
  ORG_STATUSES,
  api,
  openAuthed,
  tokenHeader,
  wsUrl,
  type OrgStatus,
  applyEvent,
  langName,
  duplicateReason,
  streamText,
  type BoloEvent,
  type Call,
  type Calls,
  type FieldView,
} from "@/lib/bolo";

const PHONE = process.env.NEXT_PUBLIC_BOLO_PHONE ?? "";
const VOICE_URL = process.env.NEXT_PUBLIC_BOLO_VOICE_URL ?? "http://localhost:7860";

// ---------------------------------------------------------------- data hook
function useCalls(enabled: boolean, onUnauthorised: () => void) {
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
    if (!enabled) return;
    api<Call[]>("/api/calls")
      .then((list) => setCalls(Object.fromEntries(list.map((c) => [c.id, c]))))
      .catch((e) => e instanceof ApiError && e.status === 401 && onUnauthorised());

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
  }, [fetchCall, enabled, onUnauthorised]);

  return { calls, connected, missed };
}

// ---------------------------------------------------------------- page
export default function Dashboard() {
  const session = useSession();
  const router = useRouter();
  const staff = isStaff(session);
  const toLogin = useCallback(() => {
    logout();
    router.replace("/login?tab=org&next=/dashboard");
  }, [router]);
  useEffect(() => {
    if (session === null || (session && !staff)) router.replace("/login?tab=org&next=/dashboard");
  }, [session, staff, router]);
  const { calls, connected, missed } = useCalls(staff, toLogin);
  const [selected, setSelected] = useState<string | null>(null);
  const [follow, setFollow] = useState(true);
  const [judge, setJudge] = useState(false);
  const [grid, setGrid] = useState(false);
  const [settings, setSettings] = useState(false);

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

  if (!staff || !session) return null;
  if (judge) return <JudgeView call={call} />;

  return (
    <div className="flex h-screen flex-col bg-stone-50 text-stone-900">
      <TopBar
        session={session}
        connected={connected}
        onJudge={enterJudge}
        settings={settings}
        onSettings={() => setSettings((v) => !v)}
      />
      <LineSettings open={settings} onClose={() => setSettings(false)} superadmin={session.kind === "superadmin"} />
      {missed && (
        <MissedCallBanner number={missed.number} scheduled={missed.scheduled} reason={missed.reason} key={missed.at} />
      )}
      <div className="flex min-h-0 flex-1 gap-4 p-4">
        <aside className="flex w-72 shrink-0 flex-col">
          <div className="flex items-center justify-between px-1 pb-2">
            <div className="flex items-center gap-2">
              <h2 className="text-xs font-semibold uppercase tracking-wide text-stone-500">Calls</h2>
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
          <StartTextCall
            onStarted={(id) => {
              setFollow(false);
              setSelected(id);
            }}
          />
          <ul className="min-h-0 flex-1 space-y-2 overflow-y-auto pr-1">
            {sorted.map((c) => (
              <li key={c.id} className="group relative">
                <DeleteCallButton id={c.id} />
                <CallCard
                  call={c}
                  selected={c.id === shown}
                  onOpen={() => {
                    setFollow(false);
                    setSelected(c.id);
                  }}
                />
              </li>
            ))}
            {sorted.length === 0 && (
              <li className="rounded-xl border border-dashed border-stone-300 px-4 py-6 text-sm text-stone-500">
                No calls yet. Call the number to start.
              </li>
            )}
          </ul>
        </aside>
        <main className="min-w-0 flex-1 overflow-hidden rounded-2xl">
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
function AccountMenu({ label, email, onSignOut }: { label: string; email: string | null; onSignOut: () => void }) {
  const [open, setOpen] = useState(false);
  return (
    <div className="relative shrink-0">
      <button
        onClick={() => setOpen((o) => !o)}
        aria-expanded={open}
        className="inline-flex items-center gap-2 rounded-full border border-stone-300 py-1 pl-1 pr-3 font-semibold hover:bg-stone-100"
      >
        <span className="grid h-6 w-6 place-items-center rounded-full bg-teal-700 text-xs text-white">
          {label.slice(0, 1).toUpperCase()}
        </span>
        <span className="max-w-[9rem] truncate">{label}</span>
      </button>
      {open ? (
        <>
          <button aria-label="Close menu" className="fixed inset-0 z-40 cursor-default" onClick={() => setOpen(false)} />
          <div className="absolute right-0 z-50 mt-2 w-56 rounded-xl border border-stone-200 bg-white p-1.5 shadow-xl">
            <div className="px-2.5 py-2 text-xs text-stone-500">
              Signed in as <span className="block truncate font-medium text-stone-800">{email ?? label}</span>
            </div>
            <button
              onClick={onSignOut}
              className="flex w-full items-center gap-2 rounded-lg px-2.5 py-2 text-sm font-medium text-stone-700 hover:bg-stone-100"
            >
              <LogOut size={15} /> Sign out
            </button>
          </div>
        </>
      ) : null}
    </div>
  );
}

function TopBar({
  session,
  connected,
  onJudge,
  settings,
  onSettings,
}: {
  session: Session;
  connected: boolean;
  onJudge: () => void;
  settings: boolean;
  onSettings: () => void;
}) {
  const router = useRouter();
  const [publicUrl, setPublicUrl] = useState<string | null>(null);
  const [line, setLine] = useState<{ title: string; lang: string } | null>(null);
  useEffect(() => {
    api<{ url: string }>("/api/public-url").then((r) => setPublicUrl(r.url)).catch(() => {});
  }, [connected]);
  useEffect(() => {
    const load = () =>
      Promise.all([
        api<{ form_id: string }>("/api/active-form"),
        api<{ language: string }>("/api/active-language"),
      ])
        .then(async ([f, l]) => {
          const title =
            f.form_id === "__builder__"
              ? "New form by voice"
              : f.form_id === "__menu__"
                ? "Menu: all organisations"
                : (await api<{ title: string }>(`/api/forms/${f.form_id}`)).title;
          setLine({ title, lang: l.language });
        })
        .catch(() => {});
    load();
    const id = setInterval(load, 8000);
    return () => clearInterval(id);
  }, [settings]);
  const navLink = "rounded-lg px-3 py-1.5 text-stone-600 hover:bg-stone-100 hover:text-stone-900";
  return (
    <header className="flex items-center gap-4 border-b border-stone-200 bg-white px-5 py-2.5">
      <Link href="/" className="shrink-0 text-xl font-bold tracking-tight">
        Bolo<span className="text-orange-600">.</span>
      </Link>
      <nav className="flex shrink-0 items-center gap-1 text-sm">
        <span className="rounded-lg bg-stone-100 px-3 py-1.5 font-semibold text-stone-900">Live</span>
        <Link href="/forms" className={navLink}>
          Forms
        </Link>
        <Link href="/backstage" className={navLink}>
          Backstage
        </Link>
        <Link href="/metrics" className={navLink}>
          Metrics
        </Link>
        <Link href="/docs" className={navLink}>
          Docs
        </Link>
      </nav>
      <div className="ml-auto flex min-w-0 items-center gap-2 text-sm">
        {line && (
          <span
            title={`${line.title} · ${line.lang === "ask" ? "Caller chooses" : langName(line.lang)}${publicUrl ? ` · ID photo links use ${publicUrl}` : ""}`}
            className="inline-flex min-w-0 items-center gap-2 rounded-full bg-emerald-50 px-3 py-1.5 font-semibold text-emerald-800"
          >
            <span className={`h-2 w-2 shrink-0 rounded-full ${connected ? "bg-emerald-500" : "bg-red-500"}`} />
            <span className="truncate">
              {connected ? "Line open" : "Offline"} · {line.title}
              <span className="font-normal text-emerald-700"> · {line.lang === "ask" ? "Caller chooses" : langName(line.lang)}</span>
            </span>
          </span>
        )}
        {PHONE && (
          <span className="inline-flex shrink-0 items-center gap-1.5 rounded-full bg-orange-600 px-3 py-1.5 font-semibold text-white">
            <PhoneCall size={15} /> {PHONE}
          </span>
        )}
        <button
          onClick={onSettings}
          aria-expanded={settings}
          title="Line settings"
          className={`inline-flex shrink-0 items-center gap-1.5 rounded-full border px-3 py-1.5 font-medium ${
            settings ? "border-stone-900 bg-stone-900 text-white" : "border-stone-300 hover:bg-stone-100"
          }`}
        >
          <Settings2 size={15} /> <span className="hidden xl:inline">Settings</span>
        </button>
        {VOICE_URL ? (
          <a
            href={VOICE_URL}
            target="_blank"
            rel="noreferrer"
            title="Talk in browser"
            className="inline-flex shrink-0 items-center gap-1.5 rounded-full border border-stone-300 px-3 py-1.5 font-medium hover:bg-stone-100"
          >
            <Mic size={15} /> <span className="hidden xl:inline">Talk</span>
          </a>
        ) : null}
        <button
          onClick={onJudge}
          title="Judge mode (full screen)"
          className="inline-flex shrink-0 items-center gap-1.5 rounded-full bg-stone-900 px-3 py-1.5 font-semibold text-white hover:bg-stone-700"
        >
          <Maximize2 size={15} /> <span className="hidden lg:inline">Judge mode</span>
        </button>
        <AccountMenu
          label={session.kind === "superadmin" ? "Bolo super-admin" : (session.org_name ?? "Account")}
          email={session.email ?? null}
          onSignOut={async () => {
            await logout();
            router.push("/");
          }}
        />
      </div>
    </header>
  );
}

function callerName(c: Call): string {
  const name = c.fields.find((f) => f.id === "full_name" || /full name|^name$/i.test(f.label))?.value;
  return name || c.caller || `Call ${c.id}`;
}

function CallCard({ call: c, selected, onOpen }: { call: Call; selected: boolean; onOpen: () => void }) {
  const shown = c.fields.filter((f) => f.visible !== false);
  const done = shown.filter((f) => f.confirmed).length;
  const needsYou = c.status === "handoff" || (c.doc_check && Object.values(c.doc_check.result ?? {}).includes("mismatch"));
  return (
    <button
      onClick={onOpen}
      className={`w-full rounded-xl border bg-white px-3.5 py-3 text-left shadow-sm transition hover:border-stone-400 ${
        selected ? "border-2 border-teal-700" : needsYou ? "border-orange-300 bg-orange-50" : "border-stone-200"
      }`}
    >
      <div className="flex items-center justify-between gap-2 text-sm">
        <span className="truncate font-semibold">{callerName(c)}</span>
        {c.status === "active" ? (
          <span className="shrink-0 font-mono text-xs font-semibold text-teal-700">
            live <CallTimer call={c} />
          </span>
        ) : (
          <StatusPill status={c.status} />
        )}
      </div>
      {c.status === "active" && (
        <div className="mt-2 h-1.5 rounded-full bg-stone-200">
          <div
            className="h-1.5 rounded-full bg-teal-700 transition-all duration-500"
            style={{ width: `${(100 * done) / Math.max(1, shown.length)}%` }}
          />
        </div>
      )}
      <div className={`mt-1.5 truncate text-xs ${needsYou ? "font-semibold text-orange-800" : "text-stone-500"}`}>
        {needsYou
          ? c.status === "handoff"
            ? c.handoff_reason || "Needs an officer"
            : "ID photo does not match"
          : `${done} of ${shown.length} answered · ${c.form_title} · ${langName(c.language)}`}
      </div>
    </button>
  );
}

function StatusPill({ status }: { status: Call["status"] }) {
  const styles: Record<Call["status"], string> = {
    active: "bg-orange-100 text-orange-800",
    submitted: "bg-emerald-100 text-emerald-800",
    handoff: "bg-violet-100 text-violet-800",
    ended: "bg-stone-200 text-stone-600",
    resumed: "bg-sky-100 text-sky-800",
    declined: "bg-stone-200 text-stone-600",
    deleted: "bg-red-100 text-red-700",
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

function StatTile({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div className="min-w-[140px] flex-1 rounded-xl border border-stone-200 bg-white px-4 py-3">
      <div className="text-xs text-stone-500">{label}</div>
      <div className="mt-0.5 text-2xl font-bold tabular-nums">{children}</div>
    </div>
  );
}

function LiveCall({ call }: { call: Call }) {
  const shownFields = call.fields.filter((f) => f.visible !== false);
  const done = shownFields.filter((f) => f.confirmed).length;
  const typed = call.typed ? Object.values(call.typed).filter((v) => v === "typed").length : null;
  return (
    <div className="flex h-full flex-col gap-3">
      <div className="flex flex-wrap gap-3">
        <StatTile label="Call time">
          <span className="font-mono">
            <CallTimer call={call} />
          </span>
        </StatTile>
        <StatTile label="Confirmed">
          {done}
          <span className="text-base text-stone-400"> / {shownFields.length}</span>
        </StatTile>
        <StatTile label={typed !== null ? "Typed into the real form" : "Language"}>
          {typed !== null ? typed : <span className="text-lg">{langName(call.language)}</span>}
        </StatTile>
        <StatTile label="AI in use">
          <span className="block truncate text-base font-semibold" title={call.llm?.model}>
            {call.llm ? call.llm.model.replace(/-latest$/, "") : "waiting"}
            {call.llm?.failed && <span className="ml-1 text-xs font-semibold text-amber-700">fallback</span>}
          </span>
        </StatTile>
      </div>
      <AccessTrail callId={call.id} />
      <div className="rounded-xl border border-stone-200 bg-white px-4 py-3">
          <div className="text-xs uppercase tracking-wide text-stone-500">{call.form_title}</div>
          <div className="mt-1 flex flex-wrap items-center gap-2">
            <span className="text-lg font-semibold">{callerName(call)}</span>
            <span className="font-mono text-xs text-stone-400">{call.id}</span>
            <StatusPill status={call.status} />
            {call.channel !== "paper" ? (
              <LanguageBadge
                language={call.language}
                ended={call.status !== "active"}
                locked={call.language_locked}
                heard={call.heard_language}
              />
            ) : null}
            {call.channel === "paper" ? (
              <span className="inline-flex items-center gap-1 rounded-full bg-stone-200 px-2.5 py-0.5 text-xs font-semibold text-stone-800">
                <FileText size={13} /> Paper form
              </span>
            ) : null}
            {call.duplicates?.length ? (
              <span
                title={call.duplicates.map((d) => `${d.reference ?? d.call_id}: ${duplicateReason(d)}`).join("\n")}
                className="inline-flex items-center gap-1 rounded-full bg-orange-100 px-2.5 py-0.5 text-xs font-semibold text-orange-800"
              >
                <Copy size={13} /> Possible duplicate of {call.duplicates.map((d) => d.reference ?? d.call_id).join(", ")}
              </span>
            ) : null}
            {call.delivery ? (
              <span
                title={call.delivery.ok ? `Delivered in ${call.delivery.attempts} try` : `${call.delivery.error} after ${call.delivery.attempts} tries`}
                className={`inline-flex items-center gap-1 rounded-full px-2.5 py-0.5 text-xs font-semibold ${
                  call.delivery.ok ? "bg-emerald-100 text-emerald-800" : "bg-red-100 text-red-800"
                }`}
              >
                <Send size={13} /> {call.delivery.ok ? `Sent to ${call.delivery.host}` : `Not sent to ${call.delivery.host}`}
              </span>
            ) : null}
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
          </div>
        <div className="mt-2 h-1.5 rounded-full bg-stone-200">
          <div
            className="h-1.5 rounded-full bg-teal-700 transition-all duration-500"
            style={{ width: `${(100 * done) / Math.max(1, shownFields.length)}%` }}
          />
        </div>
      </div>
      <div className="flex min-h-0 flex-1 flex-col gap-3 lg:flex-row">
        <div className="flex min-h-0 min-w-0 flex-1 flex-col overflow-hidden rounded-2xl border border-stone-200 bg-white">
          <Transcript call={call} />
        </div>
        <div className="flex min-h-0 flex-col overflow-y-auto rounded-2xl border border-stone-200 bg-white lg:w-[380px] lg:shrink-0">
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
        {call.transcript.length === 0 && (
          <p className="text-stone-400">
            {call.awaiting_consent ? "Waiting for the caller to agree. Nothing is shown or saved before that." : "Listening…"}
          </p>
        )}
        {call.transcript.map((l, i) =>
          l.role === "officer" ? (
            <div key={i} className="flex justify-center">
              <div className="inline-flex items-center gap-1.5 rounded-full bg-violet-100 px-3 py-1 text-xs font-semibold text-violet-800">
                <ShieldCheck size={13} /> Officer: {l.text}
              </div>
            </div>
          ) : (
          <div key={i} className={`flex ${l.role === "caller" ? "justify-end" : "justify-start"}`}>
            <div
              className={`max-w-[80%] px-4 py-2.5 ${
                l.role === "caller"
                  ? "rounded-2xl rounded-br-md bg-orange-50 ring-1 ring-orange-100"
                  : "rounded-2xl rounded-bl-md bg-teal-50 ring-1 ring-teal-100"
              }`}
            >
              <div
                className={`text-[11px] font-semibold uppercase ${
                  l.role === "caller" ? "text-orange-700" : "text-teal-700"
                }`}
              >
                {l.role === "caller" ? "Caller" : "Bolo"}
              </div>
              <div className="text-lg leading-snug">{l.text}</div>
              {l.english && l.english !== l.text && (
                <div className="mt-1 text-sm text-stone-500">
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
        <button
          className="mt-3 inline-block text-sm font-semibold text-emerald-800 underline"
          onClick={() => openAuthed(`/api/calls/${call.id}/pdf`)}
        >
          <FileText size={14} className="mr-1 inline" />
          Open filled PDF
        </button>
        <StatusControl call={call} />
      </div>
    );
  }
  if (call.status === "declined" || call.status === "deleted") {
    return (
      <div className="m-6 mb-0 rounded-xl border border-stone-300 bg-stone-100 p-4 text-sm text-stone-700">
        <div className="inline-flex items-center gap-1.5 font-semibold">
          <Ban size={16} /> {call.status === "declined" ? "Caller declined" : "Deleted at the applicant's request"}
        </div>
        <p className="mt-1">
          {call.status === "declined"
            ? "The caller did not agree to share their answers, so nothing from this call was kept."
            : `Answers, PDF and receipt were removed${call.deleted_at ? ` on ${new Date(call.deleted_at * 1000).toLocaleString()}` : ""}. Only this note remains.`}
        </p>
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

function StatusControl({ call }: { call: Call }) {
  const [reason, setReason] = useState("");
  const [asking, setAsking] = useState(false);
  const [busy, setBusy] = useState<OrgStatus | null>(null);
  const [note, setNote] = useState<string | null>(null);
  const current: OrgStatus = call.org_status ?? "received";

  async function set(status: OrgStatus, why?: string) {
    setBusy(status);
    setNote(null);
    try {
      const r = await api<{ sms: { sent?: boolean; reason?: string } }>(`/api/calls/${call.id}/status`, {
        method: "PUT",
        body: JSON.stringify({ status, reason: why || null }),
      });
      setNote(r.sms?.sent ? "SMS sent to the applicant." : `SMS not sent (${r.sms?.reason ?? "no channel"}): shown on their page.`);
      setAsking(false);
      setReason("");
    } catch (e) {
      setNote(e instanceof Error ? e.message : "Could not save");
    } finally {
      setBusy(null);
    }
  }

  return (
    <div className="mt-4 border-t border-emerald-200 pt-3">
      <div className="flex items-center gap-1.5 text-xs font-semibold uppercase tracking-wide text-emerald-900">
        <ClipboardCheck size={14} /> Application status
      </div>
      <div className="mt-2 flex flex-wrap gap-1.5">
        {ORG_STATUSES.map((s) => (
          <button
            key={s.id}
            disabled={busy !== null}
            onClick={() => (s.id === "needs_document" ? setAsking(true) : set(s.id))}
            className={`rounded-full px-3 py-1 text-xs font-semibold ${
              current === s.id ? "bg-emerald-800 text-white" : "bg-white text-stone-700 ring-1 ring-stone-300 hover:bg-stone-50"
            }`}
          >
            {s.label}
          </button>
        ))}
      </div>
      {asking ? (
        <form
          className="mt-2 flex gap-2"
          onSubmit={(e) => {
            e.preventDefault();
            if (reason.trim()) set("needs_document", reason.trim());
          }}
        >
          <input
            autoFocus
            value={reason}
            maxLength={40}
            onChange={(e) => setReason(e.target.value)}
            placeholder="Which document? e.g. Class 12 marksheet"
            className="min-w-0 flex-1 rounded-lg border border-stone-300 bg-white px-2.5 py-1.5 text-sm"
          />
          <button className="rounded-lg bg-emerald-800 px-3 py-1.5 text-sm font-semibold text-white">Send</button>
        </form>
      ) : null}
      {note ? <p className="mt-2 text-xs text-stone-600">{note}</p> : null}
      {call.status_history?.length ? (
        <ul className="mt-2 space-y-0.5 text-xs text-stone-500">
          {[...call.status_history].reverse().map((h) => (
            <li key={h.at}>
              {new Date(h.at * 1000).toLocaleString()} · {ORG_STATUSES.find((s) => s.id === h.status)?.label ?? h.status}
              {h.reason ? ` (${h.reason})` : ""} · {h.by ?? "staff"}
            </li>
          ))}
        </ul>
      ) : null}
      <p className="mt-2 text-[11px] text-stone-500">The applicant gets an SMS in their language, with &quot;Bolo never asks for money or OTPs&quot;.</p>
    </div>
  );
}

// ---------------------------------------------------------------- access log (DPDP)
type Access = { at: number; actor: string; action: string; detail: string | null };

const ACCESS_ACTIONS: Record<string, string> = {
  view: "opened",
  pdf: "downloaded the PDF",
  delete: "deleted",
  auto_delete: "auto-deleted (retention period over)",
  paper_entry: "entered it from a paper form",
  webhook: "sent it to the organisation's system",
  list: "opened the application list",
};

const accessLabel = (a: string) =>
  ACCESS_ACTIONS[a] ??
  (a.startsWith("status:") ? `set status: ${ORG_STATUSES.find((s) => s.id === a.slice(7))?.label ?? a.slice(7)}` : a);

/** Opening an application is logged; this shows who has opened or acted on it. */
function AccessTrail({ callId }: { callId: string }) {
  const [log, setLog] = useState<Access[]>([]);
  const [open, setOpen] = useState(false);
  useEffect(() => {
    let current = true;
    api<Access[]>(`/api/calls/${callId}/opened`, { method: "POST" })
      .then((l) => current && setLog(l))
      .catch(() => {});
    return () => {
      current = false;
    };
  }, [callId]);
  if (!log.length) return null;
  const people = Array.from(new Set(log.map((e) => e.actor)));
  return (
    <div className="rounded-xl border border-stone-200 bg-white px-4 py-2 text-xs text-stone-600">
      <button
        onClick={() => setOpen((o) => !o)}
        aria-expanded={open}
        className="inline-flex items-center gap-1.5 font-semibold text-stone-700 hover:text-stone-900"
      >
        <Eye size={13} /> Opened by {people.slice(0, 3).join(", ")}
        {people.length > 3 ? ` +${people.length - 3}` : ""} · access log
      </button>
      {open && (
        <ul className="mt-1.5 space-y-0.5">
          {log.slice(0, 50).map((e, i) => (
            <li key={`${e.at}-${i}`}>
              {new Date(e.at * 1000).toLocaleString()} · {e.actor} {accessLabel(e.action)}
            </li>
          ))}
        </ul>
      )}
    </div>
  );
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
  locked = false,
  heard = null,
}: {
  language: string | null;
  big?: boolean;
  ended?: boolean;
  locked?: boolean;
  heard?: string | null;
}) {
  const differs = heard && language && heard.split("-")[0] !== language.split("-")[0];
  return (
    <span
      title={
        (locked ? "Fixed for this line: the call stays in this language." : "Changes only if the caller asks.") +
        (differs ? ` Speech recognition last heard ${langName(heard)}; the call language did not change.` : "")
      }
      key={language ?? "none"}
      className={`animate-pop inline-flex items-center gap-1.5 rounded-full bg-sky-600 font-bold text-white shadow ${
        big ? "px-6 py-2 text-3xl" : "px-3.5 py-1 text-base"
      }`}
    >
      <Languages size={big ? 28 : 16} /> {language || !ended ? langName(language) : "Language unknown"}
      {locked && <Lock size={big ? 22 : 13} aria-label="fixed" />}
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
        await fetch(`${API_URL}/api/calls/${id}`, { method: "DELETE", headers: tokenHeader() });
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
                {c.channel === "paper" ? (
                  <span className="rounded-full bg-stone-200 px-2 py-0.5 font-semibold text-stone-800">Paper</span>
                ) : (
                  <span className="rounded-full bg-sky-100 px-2 py-0.5 font-semibold text-sky-800">{langName(c.language)}</span>
                )}
                {c.flagged.length > 0 && (
                  <span className="inline-flex items-center gap-1 rounded-full bg-red-100 px-2 py-0.5 font-semibold text-red-700">
                    <TriangleAlert size={12} /> {c.flagged.length} to review
                  </span>
                )}
                {c.duplicates?.length ? (
                  <span
                    title={c.duplicates.map((d) => `${d.reference ?? d.call_id}: ${duplicateReason(d)}`).join("\n")}
                    className="inline-flex items-center gap-1 rounded-full bg-orange-100 px-2 py-0.5 font-semibold text-orange-800"
                  >
                    <Copy size={12} /> Duplicate?
                  </span>
                ) : null}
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
