"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { useParams } from "next/navigation";
import { ArrowLeft, Camera, Check, Loader2, ScanLine, TriangleAlert } from "lucide-react";
import { api, errorText, upload, type OcrStatus } from "@/lib/bolo";
import { isStaff, useSession } from "@/lib/auth";

type Draft = {
  id: string;
  label: string;
  type: string;
  required: boolean;
  options: string[] | null;
  value: string | null;
  confidence: number;
  error: string | null;
  source_text: string | null;
  needs_review: boolean;
};

const SCRIPTS: [string, string][] = [
  ["en,hi", "English + Hindi / Marathi"],
  ["en,ta", "English + Tamil"],
  ["en,te", "English + Telugu"],
  ["en,kn", "English + Kannada"],
  ["en", "English only"],
];

/** Staff turn a filled paper form into an application: photo -> answers read by PaddleOCR -> check -> save. */
export default function PaperEntry() {
  const { id } = useParams<{ id: string }>();
  const session = useSession();
  const [title, setTitle] = useState("");
  const [reader, setReader] = useState<OcrStatus | null>(null);
  const [file, setFile] = useState<File | null>(null);
  const [langs, setLangs] = useState("en,hi");
  const [rows, setRows] = useState<Draft[] | null>(null);
  const [values, setValues] = useState<Record<string, string>>({});
  const [consent, setConsent] = useState(false);
  const [busy, setBusy] = useState<"read" | "save" | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [done, setDone] = useState<{ reference: string; sms: boolean } | null>(null);

  useEffect(() => {
    api<{ title: string }>(`/api/forms/${id}`)
      .then((f) => setTitle(f.title))
      .catch(() => {});
    api<OcrStatus>("/api/ocr")
      .then(setReader)
      .catch(() => setReader({ configured: false, online: false }));
  }, [id]);

  if (session && !isStaff(session)) {
    return <p className="p-8 text-stone-600">Sign in as organisation staff to enter paper forms.</p>;
  }

  async function read() {
    if (!file) return;
    setBusy("read");
    setError(null);
    setRows(null);
    try {
      const fd = new FormData();
      fd.append("file", file);
      fd.append("langs", langs);
      const r = await upload<{ fields: Draft[] }>(`/api/forms/${id}/paper/extract`, fd);
      setRows(r.fields);
      setValues(Object.fromEntries(r.fields.map((f) => [f.id, f.value ?? ""])));
      setConsent(false);
    } catch (e) {
      setError(errorText(e));
    } finally {
      setBusy(null);
    }
  }

  async function save() {
    if (!rows) return;
    setBusy("save");
    setError(null);
    try {
      // An answer staff changed counts as checked; an untouched one keeps the reader's confidence.
      const confidence = Object.fromEntries(
        rows.map((f) => [f.id, (values[f.id] ?? "") !== (f.value ?? "") ? 1 : f.confidence || 1]),
      );
      const r = await api<{ reference: string; receipt: { sent?: boolean } | null }>(`/api/forms/${id}/paper/submit`, {
        method: "POST",
        body: JSON.stringify({ values, confidence, consent_signed: consent }),
      });
      setDone({ reference: r.reference, sms: !!r.receipt?.sent });
    } catch (e) {
      setError(errorText(e));
    } finally {
      setBusy(null);
    }
  }

  function reset() {
    setFile(null);
    setRows(null);
    setValues({});
    setConsent(false);
    setDone(null);
    setError(null);
  }

  const toCheck = rows?.filter((f) => f.needs_review && (values[f.id] ?? "") === (f.value ?? "")).length ?? 0;

  return (
    <div className="mx-auto max-w-3xl px-4 py-6">
      <Link href="/forms" className="inline-flex items-center gap-1 text-sm text-stone-600 hover:text-stone-900">
        <ArrowLeft size={15} /> Forms
      </Link>
      <h1 className="mt-2 text-2xl font-bold text-stone-900">Enter a paper form</h1>
      <p className="mt-1 text-sm text-stone-600">
        {title ? <b>{title}</b> : null} Take a photo of a filled form (or upload a PDF). Bolo reads it, you check each
        answer, and it is saved as an application with a reference number and SMS receipt.
      </p>

      {reader && !reader.online ? (
        <p className="mt-4 rounded-lg bg-amber-50 px-3 py-2 text-sm text-amber-900">
          {reader.reason ?? "The paper-form reader is offline."}
        </p>
      ) : null}

      {done ? (
        <section className="mt-5 rounded-2xl border border-emerald-200 bg-emerald-50 p-5">
          <div className="flex items-center gap-2 text-lg font-semibold text-emerald-900">
            <Check size={20} /> Saved as {done.reference}
          </div>
          <p className="mt-1 text-sm text-emerald-900">
            {done.sms ? "The applicant gets an SMS receipt." : "No SMS was sent (no phone number, or SMS is off)."} It
            is on the dashboard with a Paper badge.
          </p>
          <button
            onClick={reset}
            className="mt-3 rounded-lg bg-emerald-800 px-4 py-2 text-sm font-semibold text-white hover:bg-emerald-900"
          >
            Enter another form
          </button>
        </section>
      ) : (
        <>
          <section className="mt-5 flex flex-wrap items-end gap-3 rounded-2xl border border-stone-200 bg-white p-4">
            <label className="flex-1 text-sm font-semibold text-stone-800">
              Photo or PDF of the filled form
              <input
                type="file"
                accept="image/*,application/pdf"
                capture="environment"
                onChange={(e) => setFile(e.target.files?.[0] ?? null)}
                className="mt-1 block w-full text-sm text-stone-700 file:mr-3 file:rounded-lg file:border-0 file:bg-stone-100 file:px-3 file:py-1.5 file:font-semibold"
              />
            </label>
            <label className="text-sm font-semibold text-stone-800">
              Written in
              <select
                value={langs}
                onChange={(e) => setLangs(e.target.value)}
                className="mt-1 block rounded-lg border border-stone-300 bg-white px-2 py-1.5 text-sm font-normal"
              >
                {SCRIPTS.map(([v, l]) => (
                  <option key={v} value={v}>
                    {l}
                  </option>
                ))}
              </select>
            </label>
            <button
              onClick={read}
              disabled={!file || busy !== null || reader?.online === false}
              className="inline-flex items-center gap-1.5 rounded-lg bg-stone-900 px-4 py-2 text-sm font-semibold text-white hover:bg-stone-700 disabled:opacity-50"
            >
              {busy === "read" ? <Loader2 size={15} className="animate-spin" /> : <ScanLine size={15} />} Read the form
            </button>
          </section>

          {rows ? (
            <section className="mt-5 rounded-2xl border border-stone-200 bg-white">
              <div className="flex items-center justify-between border-b border-stone-100 px-4 py-3 text-sm">
                <span className="font-semibold text-stone-900">Check the answers</span>
                {toCheck ? (
                  <span className="inline-flex items-center gap-1 font-semibold text-amber-800">
                    <TriangleAlert size={14} /> {toCheck} to check
                  </span>
                ) : (
                  <span className="text-emerald-800">All answers read clearly</span>
                )}
              </div>
              <ul className="divide-y divide-stone-100">
                {rows.map((f) => {
                  const changed = (values[f.id] ?? "") !== (f.value ?? "");
                  const flag = f.needs_review && !changed;
                  return (
                    <li key={f.id} className={`px-4 py-3 ${flag ? "bg-amber-50" : ""}`}>
                      <label className="block text-sm font-semibold text-stone-800" htmlFor={`v-${f.id}`}>
                        {f.label}
                        {f.required ? <span className="text-red-700"> *</span> : null}
                      </label>
                      {f.options?.length ? (
                        <select
                          id={`v-${f.id}`}
                          value={values[f.id] ?? ""}
                          onChange={(e) => setValues({ ...values, [f.id]: e.target.value })}
                          className="mt-1 w-full rounded-lg border border-stone-300 bg-white px-2.5 py-1.5 text-sm"
                        >
                          <option value="">(not answered)</option>
                          {f.options.map((o) => (
                            <option key={o} value={o}>
                              {o}
                            </option>
                          ))}
                        </select>
                      ) : (
                        <input
                          id={`v-${f.id}`}
                          value={values[f.id] ?? ""}
                          onChange={(e) => setValues({ ...values, [f.id]: e.target.value })}
                          placeholder="(not answered)"
                          className="mt-1 w-full rounded-lg border border-stone-300 bg-white px-2.5 py-1.5 text-sm"
                        />
                      )}
                      <p className="mt-1 text-xs text-stone-600">
                        {f.source_text ? <>Read on the form: &ldquo;{f.source_text}&rdquo;</> : "Not found on the form."}
                        {f.value ? ` · ${Math.round(f.confidence * 100)}% sure` : ""}
                        {f.error ? <span className="text-red-700"> · {f.error}</span> : null}
                      </p>
                    </li>
                  );
                })}
              </ul>
              <div className="space-y-3 border-t border-stone-100 px-4 py-4">
                <label className="flex items-start gap-2 text-sm text-stone-800">
                  <input type="checkbox" checked={consent} onChange={(e) => setConsent(e.target.checked)} className="mt-0.5" />
                  The applicant signed the consent on the paper form to share these answers with the organisation.
                </label>
                <button
                  onClick={save}
                  disabled={!consent || busy !== null}
                  className="inline-flex items-center gap-1.5 rounded-lg bg-teal-700 px-4 py-2 text-sm font-semibold text-white hover:bg-teal-800 disabled:opacity-50"
                >
                  {busy === "save" ? <Loader2 size={15} className="animate-spin" /> : <Check size={15} />} Save application
                </button>
              </div>
            </section>
          ) : (
            <p className="mt-4 inline-flex items-center gap-1.5 text-sm text-stone-500">
              <Camera size={15} /> Flat page, good light, the whole form in the photo.
            </p>
          )}
        </>
      )}
      {error ? (
        <p role="alert" className="mt-4 rounded-lg bg-red-50 px-3 py-2 text-sm text-red-800">
          {error}
        </p>
      ) : null}
    </div>
  );
}
