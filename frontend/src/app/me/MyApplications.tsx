"use client";

import { useCallback, useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import { FileText, KeyRound, Loader2, LogOut, Phone, ShieldCheck, Trash2 } from "lucide-react";
import { API_URL, ApiError, api, tokenHeader } from "@/lib/bolo";
import { logout, useSession } from "@/lib/auth";

type App = {
  call_id: string;
  org_name: string;
  form_title: string;
  reference: string | null;
  status: string;
  org_status: string | null;
  org_status_reason: string | null;
  started_at: number;
  receipt: { body?: string; channel?: string | null; sent?: boolean } | null;
  pdf_url: string;
};

const STATUS: Record<string, [string, string]> = {
  received: ["Received", "bg-stone-100 text-stone-700"],
  under_review: ["Under review", "bg-amber-100 text-amber-800"],
  approved: ["Approved", "bg-emerald-100 text-emerald-800"],
  needs_document: ["Needs a document", "bg-orange-100 text-orange-800"],
  rejected: ["Not approved", "bg-red-100 text-red-700"],
  ended: ["Not finished: call again to continue", "bg-sky-100 text-sky-800"],
  handoff: ["An officer will call you", "bg-sky-100 text-sky-800"],
};

export default function MyApplications() {
  const s = useSession();
  const router = useRouter();
  const [apps, setApps] = useState<App[] | null>(null);
  const [phoneLine, setPhoneLine] = useState<string | null>(null);

  const load = useCallback(() => {
    api<App[]>("/api/me/applications")
      .then(setApps)
      .catch((e) => {
        if (e instanceof ApiError && e.status === 401) {
          logout();
          router.replace("/login");
        }
      });
  }, [router]);

  useEffect(() => {
    if (s === undefined) return;
    if (!s || s.kind !== "applicant") {
      router.replace("/login");
      return;
    }
    load();
    api<{ phone: string | null }>("/api/public/directory").then((d) => setPhoneLine(d.phone)).catch(() => {});
  }, [s, router, load]);

  async function openPdf(a: App) {
    const r = await fetch(API_URL + a.pdf_url, { headers: tokenHeader() });
    if (!r.ok) return;
    window.open(URL.createObjectURL(await r.blob()), "_blank");
  }

  if (!s || s.kind !== "applicant") return null;

  return (
    <section className="relative z-10 mx-auto w-full max-w-3xl px-6 pb-24 pt-8">
      <div className="flex flex-wrap items-end justify-between gap-4 text-white">
        <div>
          <h1 className="text-4xl font-semibold tracking-tight drop-shadow">My applications</h1>
          <p className="mt-1 text-white/85">
            +91 {s.phone?.slice(0, 5)} {s.phone?.slice(5)} · every organisation you applied to through Bolo
          </p>
        </div>
        <button
          onClick={async () => {
            await logout();
            router.push("/");
          }}
          className="inline-flex items-center gap-2 rounded-full bg-white/15 px-4 py-2 text-sm font-semibold hover:bg-white/25"
        >
          <LogOut size={15} /> Sign out
        </button>
      </div>

      <div className="mt-6 divide-y divide-stone-200 rounded-3xl bg-white px-6 text-stone-900 shadow-[0_20px_50px_-20px_rgba(15,23,42,0.45)]">
        {apps === null ? (
          <div className="flex items-center gap-2 py-8 text-stone-500">
            <Loader2 size={16} className="animate-spin" /> Loading
          </div>
        ) : apps.length === 0 ? (
          <p className="py-8 text-stone-600">No applications from this number yet.</p>
        ) : (
          apps.map((a) => {
            const key = a.org_status ?? (a.status === "submitted" ? "received" : a.status);
            const [label, cls] = STATUS[key] ?? [key, "bg-stone-100 text-stone-700"];
            return (
              <div key={a.call_id} className="py-5">
                <div className="flex flex-wrap items-start gap-3">
                  <div className="min-w-0 flex-1">
                    <h2 className="text-lg font-semibold leading-snug">{a.org_name}</h2>
                    <p className="text-sm text-stone-600">
                      {a.form_title} · {new Date(a.started_at * 1000).toLocaleDateString()}
                    </p>
                  </div>
                  <span className={`rounded-full px-3 py-1 text-sm font-semibold ${cls}`}>{label}</span>
                </div>
                {a.org_status_reason ? (
                  <p className="mt-2 text-sm text-orange-800">Needed: {a.org_status_reason}</p>
                ) : null}
                <div className="mt-3 flex flex-wrap items-center gap-x-5 gap-y-2 text-sm">
                  {a.reference ? <span className="font-mono text-stone-700">{a.reference}</span> : null}
                  {a.status === "submitted" ? (
                    <button onClick={() => openPdf(a)} className="inline-flex items-center gap-1.5 font-semibold text-teal-700 hover:text-teal-900">
                      <FileText size={15} /> Filled form (PDF)
                    </button>
                  ) : null}
                  {a.status === "ended" && phoneLine ? (
                    <a href={`tel:${phoneLine.replace(/\s/g, "")}`} className="inline-flex items-center gap-1.5 font-semibold text-teal-700">
                      <Phone size={15} /> Call {phoneLine} to continue
                    </a>
                  ) : null}
                </div>
                {a.receipt?.body ? <p className="mt-2 text-xs text-stone-500">Receipt: {a.receipt.body}</p> : null}
              </div>
            );
          })
        )}
      </div>

      <p className="mt-5 flex items-start gap-2 text-sm text-white/90">
        <ShieldCheck size={16} className="mt-0.5 shrink-0" /> No smartphone? Call the Bolo number and ask
        &quot;mera application ka status?&quot;. Bolo never asks for money or OTPs.
      </p>

      <DeleteMyData onDone={() => router.push("/")} />
    </section>
  );
}

function DeleteMyData({ onDone }: { onDone: () => void }) {
  const [step, setStep] = useState<"idle" | "confirm" | "code" | "done">("idle");
  const [code, setCode] = useState("");
  const [msg, setMsg] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function send() {
    setBusy(true);
    setMsg(null);
    try {
      const r = await api<{ sent: boolean; count: number }>("/api/me/delete", { method: "POST", body: "{}" });
      if (!r.count) setMsg("Nothing is saved for this number.");
      else setStep("code");
    } catch (e) {
      setMsg(e instanceof Error ? e.message : "Could not send the code");
    } finally {
      setBusy(false);
    }
  }

  async function confirm() {
    setBusy(true);
    setMsg(null);
    try {
      const r = await api<{ deleted: number }>("/api/me/delete", { method: "POST", body: JSON.stringify({ code }) });
      setStep("done");
      setMsg(`Deleted ${r.deleted} application(s). An SMS confirms it.`);
      await logout();
      setTimeout(onDone, 2500);
    } catch {
      setMsg("Wrong or expired code. Nothing was deleted.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="mt-10 border-t border-white/25 pt-6 text-white">
      <h2 className="flex items-center gap-2 text-xl font-semibold"><Trash2 size={18} /> Delete my data</h2>
      <p className="mt-1 text-sm text-white/80">
        Removes your answers, PDFs and receipts at every organisation. They keep only a note that you asked for deletion.
        This cannot be undone. On a call, say &quot;mera data hata do&quot;.
      </p>
      {step === "idle" ? (
        <button onClick={() => setStep("confirm")} className="mt-4 rounded-full bg-white/15 px-4 py-2 text-sm font-semibold hover:bg-white/25">
          Delete my data
        </button>
      ) : null}
      {step === "confirm" ? (
        <div className="mt-4 flex flex-wrap items-center gap-3">
          <span className="text-sm">We will send a code by SMS to confirm.</span>
          <button disabled={busy} onClick={send} className="rounded-full bg-red-600 px-4 py-2 text-sm font-semibold hover:bg-red-700 disabled:opacity-50">
            Send code
          </button>
          <button onClick={() => setStep("idle")} className="text-sm text-white/80 hover:text-white">Cancel</button>
        </div>
      ) : null}
      {step === "code" ? (
        <div className="mt-4 flex flex-wrap items-center gap-3">
          <div className="relative">
            <KeyRound size={15} className="absolute left-3 top-2.5 text-stone-400" />
            <input
              inputMode="numeric"
              maxLength={6}
              value={code}
              onChange={(e) => setCode(e.target.value.replace(/\D/g, ""))}
              placeholder="6-digit code"
              className="w-40 rounded-full bg-white py-2 pl-9 pr-3 text-sm tracking-widest text-stone-900 outline-none"
            />
          </div>
          <button disabled={busy || code.length !== 6} onClick={confirm} className="rounded-full bg-red-600 px-4 py-2 text-sm font-semibold hover:bg-red-700 disabled:opacity-50">
            Delete everything
          </button>
        </div>
      ) : null}
      {msg ? <p className="mt-3 text-sm">{msg}</p> : null}
    </div>
  );
}
