"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { ApiError, api, langName } from "@/lib/bolo";
import { isStaff, logout, useSession } from "@/lib/auth";

type Dist = { n: number; p50: number | null; p95: number | null };
type CallStats = {
  total: number;
  outcomes: Record<string, number>;
  consented: number;
  consent_rate: number | null;
  completion_rate: number | null;
  submitted_duration_s: Dist;
};
type Summary = {
  days: number;
  calls: CallStats;
  turns: {
    voice: { end_of_speech_to_first_audio_ms: Dist; stt_ms: Dist; to_first_text_ms: Dist };
    backend: {
      first_text_ms: Dist;
      reply_ms: Dist;
      turns: number;
      turns_with_failover: number;
      failover_rate: number | null;
      providers: Record<string, number>;
      ai_rounds_per_turn: number | null;
    };
  };
  fields: { most_corrected: { field_id: string; corrections: number }[] };
  by_language: Record<string, CallStats & { end_of_speech_to_first_audio_ms: Dist }>;
};

const OUTCOMES: Record<string, string> = {
  submitted: "Submitted",
  abandoned: "Agreed, then stopped before submitting",
  handoff: "Asked for a person",
  declined_consent: "Said no to sharing answers",
  hung_up_before_consent: "Hung up before answering the consent question",
  menu_only: "Only checked a status on the shared line",
  resumed: "Continued on a later call",
  deleted: "Deleted their data",
  active: "Still on the call",
};

const pct = (x: number | null) => (x == null ? "–" : `${Math.round(x * 100)}%`);
const ms = (x: number | null) => (x == null ? "–" : x >= 1000 ? `${(x / 1000).toFixed(2)} s` : `${Math.round(x)} ms`);
const secs = (x: number | null) => (x == null ? "–" : `${Math.round(x)} s`);

function Row({ label, d, fmt = ms }: { label: string; d: Dist; fmt?: (x: number | null) => string }) {
  return (
    <tr className="border-t border-stone-100">
      <td className="py-2 pr-4 text-stone-700">{label}</td>
      <td className="py-2 pr-4 text-right tabular-nums">{fmt(d.p50)}</td>
      <td className="py-2 pr-4 text-right tabular-nums">{fmt(d.p95)}</td>
      <td className="py-2 text-right tabular-nums text-stone-500">{d.n}</td>
    </tr>
  );
}

/** Measured numbers for the organisation's calls. Every figure shows how many calls or turns it comes from. */
export default function MetricsView() {
  const session = useSession();
  const router = useRouter();
  const staff = isStaff(session);
  const [days, setDays] = useState(30);
  const [data, setData] = useState<Summary | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (session === null || (session && !staff)) router.replace("/login?tab=org&next=/metrics");
  }, [session, staff, router]);

  useEffect(() => {
    if (!staff) return;
    let live = true;
    api<Summary>(`/api/metrics?days=${days}`)
      .then((d) => live && (setData(d), setError(null)))
      .catch((e) => {
        if (e instanceof ApiError && e.status === 401) {
          logout();
          router.replace("/login?tab=org&next=/metrics");
        } else if (live) setError("Could not load the numbers. Is the backend running?");
      });
    return () => {
      live = false;
    };
  }, [staff, days, router]);

  const c = data?.calls;
  const v = data?.turns.voice;
  const b = data?.turns.backend;
  return (
    <main className="mx-auto max-w-4xl px-5 py-8">
      <div className="flex flex-wrap items-center gap-3">
        <Link href="/dashboard" className="text-sm text-stone-600 hover:text-stone-900">
          ← Dashboard
        </Link>
        <h1 className="text-2xl font-bold tracking-tight">Measured numbers</h1>
        <label className="ml-auto flex items-center gap-2 text-sm text-stone-600">
          Last
          <select
            value={days}
            onChange={(e) => setDays(Number(e.target.value))}
            className="rounded-lg border border-stone-300 bg-white px-2 py-1"
          >
            {[1, 7, 30, 90].map((d) => (
              <option key={d} value={d}>
                {d === 1 ? "24 hours" : `${d} days`}
              </option>
            ))}
          </select>
        </label>
      </div>
      <p className="mt-2 text-sm text-stone-600">
        Recorded on every call. Each line shows how many calls or turns it is based on; a number from a handful of test
        calls says little.
      </p>
      {error && <p className="mt-6 rounded-lg bg-red-50 px-4 py-3 text-sm text-red-800">{error}</p>}
      {!data && !error && <p className="mt-6 text-stone-500">Loading…</p>}
      {c && c.total === 0 && <p className="mt-6 text-stone-500">No calls in this period.</p>}
      {c && v && b && c.total > 0 && (
        <>
          <section className="mt-8">
            <h2 className="text-lg font-semibold">Calls</h2>
            <dl className="mt-3 grid grid-cols-2 gap-3 sm:grid-cols-4">
              {[
                ["Calls", String(c.total)],
                ["Agreed to share answers", `${pct(c.consent_rate)}`],
                ["Submitted, of those who agreed", pct(c.completion_rate)],
                ["Typical length of a submitted call", secs(c.submitted_duration_s.p50)],
              ].map(([k, val]) => (
                <div key={k} className="rounded-xl border border-stone-200 bg-white px-4 py-3">
                  <dt className="text-xs text-stone-500">{k}</dt>
                  <dd className="mt-1 text-xl font-semibold tabular-nums">{val}</dd>
                </div>
              ))}
            </dl>
            <table className="mt-4 w-full text-sm">
              <tbody>
                {Object.entries(c.outcomes)
                  .sort((x, y) => y[1] - x[1])
                  .map(([k, n]) => (
                    <tr key={k} className="border-t border-stone-100">
                      <td className="py-2 pr-4 text-stone-700">{OUTCOMES[k] ?? k}</td>
                      <td className="py-2 text-right tabular-nums">{n}</td>
                    </tr>
                  ))}
              </tbody>
            </table>
          </section>

          <section className="mt-10">
            <h2 className="text-lg font-semibold">Waiting time on each turn</h2>
            <p className="mt-1 text-sm text-stone-600">
              From the moment Bolo decides the caller has stopped speaking. The caller also waits for the silence Bolo
              listens for before deciding (set by BOLO_VAD_STOP_SECS).
            </p>
            <table className="mt-3 w-full text-sm">
              <thead>
                <tr className="text-left text-xs text-stone-500">
                  <th className="pb-1 font-normal">Phone calls (voice bot)</th>
                  <th className="pb-1 text-right font-normal">Typical (p50)</th>
                  <th className="pb-1 text-right font-normal">Slow (p95)</th>
                  <th className="pb-1 text-right font-normal">Turns</th>
                </tr>
              </thead>
              <tbody>
                <Row label="Until Bolo starts speaking" d={v.end_of_speech_to_first_audio_ms} />
                <Row label="Until the words are recognised" d={v.stt_ms} />
                <Row label="Until the first words of the reply are ready" d={v.to_first_text_ms} />
              </tbody>
            </table>
            <table className="mt-6 w-full text-sm">
              <thead>
                <tr className="text-left text-xs text-stone-500">
                  <th className="pb-1 font-normal">Backend (all calls, typed test calls too)</th>
                  <th className="pb-1 text-right font-normal">Typical (p50)</th>
                  <th className="pb-1 text-right font-normal">Slow (p95)</th>
                  <th className="pb-1 text-right font-normal">Turns</th>
                </tr>
              </thead>
              <tbody>
                <Row label="First words of the reply" d={b.first_text_ms} />
                <Row label="Whole reply" d={b.reply_ms} />
              </tbody>
            </table>
            <p className="mt-3 text-sm text-stone-700">
              AI provider failed and the next took over on {b.turns_with_failover} of {b.turns} turns (
              {pct(b.failover_rate)}). Answered by:{" "}
              {Object.entries(b.providers)
                .map(([p, n]) => `${p} ${n}`)
                .join(", ") || "–"}
              . AI requests per turn: {b.ai_rounds_per_turn ?? "–"}.
            </p>
          </section>

          <section className="mt-10">
            <h2 className="text-lg font-semibold">By language</h2>
            <table className="mt-3 w-full text-sm">
              <thead>
                <tr className="text-left text-xs text-stone-500">
                  <th className="pb-1 font-normal">Language</th>
                  <th className="pb-1 text-right font-normal">Calls</th>
                  <th className="pb-1 text-right font-normal">Submitted, of those who agreed</th>
                  <th className="pb-1 text-right font-normal">Typical wait (turns)</th>
                </tr>
              </thead>
              <tbody>
                {Object.entries(data.by_language).map(([lang, s]) => (
                  <tr key={lang} className="border-t border-stone-100">
                    <td className="py-2 pr-4">{lang === "unknown" ? "Not known" : langName(lang)}</td>
                    <td className="py-2 pr-4 text-right tabular-nums">{s.total}</td>
                    <td className="py-2 pr-4 text-right tabular-nums">{pct(s.completion_rate)}</td>
                    <td className="py-2 text-right tabular-nums">
                      {ms(s.end_of_speech_to_first_audio_ms.p50)}{" "}
                      <span className="text-stone-500">({s.end_of_speech_to_first_audio_ms.n})</span>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </section>

          <section className="mt-10">
            <h2 className="text-lg font-semibold">Answers callers corrected most</h2>
            {data.fields.most_corrected.length === 0 ? (
              <p className="mt-2 text-sm text-stone-500">No corrections in this period.</p>
            ) : (
              <table className="mt-3 w-full text-sm">
                <tbody>
                  {data.fields.most_corrected.map((f) => (
                    <tr key={f.field_id} className="border-t border-stone-100">
                      <td className="py-2 pr-4 font-mono text-stone-700">{f.field_id}</td>
                      <td className="py-2 text-right tabular-nums">{f.corrections}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}
          </section>
        </>
      )}
    </main>
  );
}
