"use client";

import { useCallback, useEffect, useState } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import { CheckCircle2, CircleDashed, Clock, FileWarning, Loader2, Phone, Search, ShieldCheck, XCircle } from "lucide-react";
import { ApiError, api } from "@/lib/bolo";

type Tracked = {
  reference: string;
  org_name: string;
  form_title: string;
  status: string;
  reason: string | null;
  submitted_at: number | null;
  history: { status: string; at: number }[];
};

const STATUS: Record<string, { label: string; text: string; cls: string; Icon: typeof Clock }> = {
  received: { label: "Received", text: "Your application has reached the organisation.", cls: "bg-stone-100 text-stone-800", Icon: CheckCircle2 },
  under_review: { label: "Under review", text: "The organisation is checking your application.", cls: "bg-amber-100 text-amber-900", Icon: Clock },
  approved: { label: "Approved", text: "Good news: your application was approved.", cls: "bg-emerald-100 text-emerald-900", Icon: CheckCircle2 },
  needs_document: { label: "Needs a document", text: "The organisation needs one more document from you.", cls: "bg-orange-100 text-orange-900", Icon: FileWarning },
  rejected: { label: "Not approved", text: "Sorry, this application was not approved.", cls: "bg-red-100 text-red-800", Icon: XCircle },
  ended: { label: "Not finished", text: "This application was not completed. Call again from the same number to continue.", cls: "bg-sky-100 text-sky-900", Icon: CircleDashed },
  handoff: { label: "Officer will call", text: "An officer will call you back on your number.", cls: "bg-violet-100 text-violet-900", Icon: Phone },
};

const when = (t: number) =>
  new Date(t * 1000).toLocaleString(undefined, { day: "numeric", month: "short", hour: "numeric", minute: "2-digit" });

export default function TrackForm() {
  const params = useSearchParams();
  const router = useRouter();
  const [ref, setRef] = useState(params.get("ref") ?? "");
  const [result, setResult] = useState<Tracked | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const look = useCallback(
    async (value: string) => {
      const clean = value.trim().toUpperCase().replace(/\s+/g, "");
      if (!clean) return;
      setBusy(true);
      setError(null);
      setResult(null);
      try {
        setResult(await api<Tracked>(`/api/public/track/${encodeURIComponent(clean)}`));
        router.replace(`/track?ref=${encodeURIComponent(clean)}`, { scroll: false });
      } catch (e) {
        setError(
          e instanceof ApiError && e.status === 404
            ? "No application has that reference. Check the SMS and try again."
            : "Could not check right now. Try again in a minute.",
        );
      } finally {
        setBusy(false);
      }
    },
    [router],
  );

  // A shared link (/track?ref=...) looks the reference up once on arrival.
  const initialRef = params.get("ref");
  useEffect(() => {
    if (!initialRef) return;
    const t = setTimeout(() => look(initialRef), 0);
    return () => clearTimeout(t);
  }, [initialRef, look]);

  const s = result ? STATUS[result.status] ?? STATUS.received : null;

  return (
    <div className="mt-8 text-left">
      <form
        onSubmit={(e) => {
          e.preventDefault();
          look(ref);
        }}
        className="flex gap-2 rounded-2xl bg-white p-2 shadow-2xl"
      >
        <label htmlFor="ref" className="sr-only">
          Reference number
        </label>
        <input
          id="ref"
          value={ref}
          onChange={(e) => setRef(e.target.value)}
          placeholder="BOLO-261202-1F5C"
          autoCapitalize="characters"
          autoComplete="off"
          className="min-w-0 flex-1 rounded-xl px-3 py-2.5 font-mono text-lg uppercase tracking-wide text-stone-900 outline-none placeholder:normal-case placeholder:tracking-normal placeholder:text-stone-400"
        />
        <button
          disabled={busy || !ref.trim()}
          className="inline-flex items-center gap-2 rounded-xl bg-stone-900 px-5 font-semibold text-white hover:bg-stone-700 disabled:opacity-50"
        >
          {busy ? <Loader2 size={17} className="animate-spin" /> : <Search size={17} />} Track
        </button>
      </form>

      {error ? <p className="mt-4 rounded-xl bg-white/90 px-4 py-3 text-sm text-red-700 shadow">{error}</p> : null}

      {result && s ? (
        <div className="hero-msg mt-6 rounded-3xl bg-white p-6 text-stone-900 shadow-2xl">
          <div className="flex flex-wrap items-start justify-between gap-3">
            <div>
              <div className="font-mono text-sm text-stone-500">{result.reference}</div>
              <h2 className="mt-1 text-2xl font-semibold tracking-tight">{result.org_name}</h2>
              <p className="text-sm text-stone-600">{result.form_title}</p>
            </div>
            <span className={`inline-flex items-center gap-1.5 rounded-full px-3 py-1.5 text-sm font-semibold ${s.cls}`}>
              <s.Icon size={16} /> {s.label}
            </span>
          </div>
          <p className="mt-4 text-[15px] text-stone-700">{s.text}</p>
          {result.reason ? (
            <p className="mt-2 rounded-xl bg-orange-50 px-4 py-3 text-sm text-orange-900">
              <b>Needed:</b> {result.reason}. Call the Bolo number to send it, or contact {result.org_name}.
            </p>
          ) : null}

          <ol className="mt-6 space-y-3 border-l-2 border-stone-200 pl-5">
            {result.submitted_at ? (
              <li className="relative">
                <span className="absolute -left-[27px] top-1 h-3 w-3 rounded-full bg-teal-600 ring-4 ring-white" />
                <div className="text-sm font-semibold">Submitted by phone</div>
                <div className="text-xs text-stone-500">{when(result.submitted_at)}</div>
              </li>
            ) : null}
            {result.history.map((h) => (
              <li key={h.at} className="relative">
                <span className="absolute -left-[27px] top-1 h-3 w-3 rounded-full bg-stone-400 ring-4 ring-white" />
                <div className="text-sm font-semibold">{STATUS[h.status]?.label ?? h.status}</div>
                <div className="text-xs text-stone-500">{when(h.at)}</div>
              </li>
            ))}
          </ol>
        </div>
      ) : null}

      <p className="mt-6 flex items-start gap-2 text-sm text-white/90">
        <ShieldCheck size={16} className="mt-0.5 shrink-0" />
        Only the status is shown here, never your answers. No smartphone? Call the Bolo number and ask
        &quot;mera application ka status?&quot;. Bolo never asks for money or OTPs.
      </p>
    </div>
  );
}
