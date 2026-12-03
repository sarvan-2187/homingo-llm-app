"use client";

import { useCallback, useEffect, useMemo, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { Check, FileText, Hash, Link2, Loader2, LogOut, Mic, Pencil, Plus, ScanLine, Send, X } from "lucide-react";
import { API_URL, ApiError, api, errorText, upload, type OcrStatus } from "@/lib/bolo";
import { isStaff, logout, useSession } from "@/lib/auth";

type FormRow = {
  form_id: string;
  title: string;
  organisation: string;
  category: string;
  fields: number;
  listed: boolean;
  code: string | null;
  active: boolean;
  brand: { color: string };
};

type ImportState = { url: string; status: "waiting" | "working" | "done" | "error"; note?: string };

/** Organisation staff: every form in one table. Open or close many at once, set each form's phone code,
 * and add several forms from links in one go. */
export default function FormsManager() {
  const session = useSession();
  const router = useRouter();
  const staff = isStaff(session);
  const [forms, setForms] = useState<FormRow[] | null>(null);
  const [picked, setPicked] = useState<Set<string>>(new Set());
  const [msg, setMsg] = useState<{ text: string; error?: boolean } | null>(null);
  const [links, setLinks] = useState("");
  const [imports, setImports] = useState<ImportState[]>([]);
  const [reader, setReader] = useState<OcrStatus | null>(null);
  const [scan, setScan] = useState<{ busy: boolean; note?: string; error?: boolean }>({ busy: false });

  useEffect(() => {
    if (session === null || (session && !staff)) router.replace("/login?tab=org&next=/forms");
  }, [session, staff, router]);

  const load = useCallback(() => {
    api<FormRow[]>("/api/forms")
      .then(setForms)
      .catch((e) => {
        if (e instanceof ApiError && e.status === 401) {
          logout();
          router.replace("/login?tab=org&next=/forms");
        }
      });
  }, [router]);

  useEffect(() => {
    if (!staff) return;
    const t = setTimeout(load, 0);
    api<OcrStatus>("/api/ocr").then(setReader).catch(() => setReader(null));
    return () => clearTimeout(t);
  }, [staff, load]);

  async function scanBlank(file: File) {
    setScan({ busy: true });
    try {
      const fd = new FormData();
      fd.append("file", file);
      const r = await upload<{ title: string; fields: string[] }>("/api/forms/from-scan", fd);
      setScan({ busy: false, note: `Added "${r.title}" with ${r.fields.length} questions. Check them with Edit questions.` });
      load();
    } catch (e) {
      setScan({ busy: false, note: errorText(e), error: true });
    }
  }

  const allPicked = useMemo(() => !!forms?.length && forms.every((f) => picked.has(f.form_id)), [forms, picked]);

  function toggle(id: string) {
    setPicked((p) => {
      const n = new Set(p);
      if (n.has(id)) n.delete(id);
      else n.add(id);
      return n;
    });
  }

  async function setListed(ids: string[], listed: boolean) {
    setMsg(null);
    const results = await Promise.allSettled(
      ids.map((id) => api(`/api/forms/${id}/listed`, { method: "PUT", body: JSON.stringify({ listed }) })),
    );
    const failed = results.filter((r) => r.status === "rejected").length;
    setMsg(
      failed
        ? { text: `${failed} of ${ids.length} could not be changed.`, error: true }
        : { text: `${ids.length} form${ids.length === 1 ? "" : "s"} ${listed ? "opened" : "closed"} to callers.` },
    );
    load();
  }

  async function saveCode(id: string, code: string) {
    setMsg(null);
    try {
      await api(`/api/forms/${id}/code`, { method: "PUT", body: JSON.stringify({ code }) });
      setMsg({ text: `Callers can now dial ${code} for this form.` });
    } catch (e) {
      const detail = e instanceof Error ? e.message.replace(/^\d+ /, "") : "Could not save";
      let text = detail;
      try {
        text = JSON.parse(detail).detail ?? detail;
      } catch {}
      setMsg({ text, error: true });
    }
    load();
  }

  async function importAll() {
    const urls = links
      .split(/\s+/)
      .map((u) => u.trim())
      .filter((u) => u.startsWith("http"));
    if (!urls.length) return;
    const state: ImportState[] = urls.map((url) => ({ url, status: "waiting" }));
    setImports([...state]);
    for (let i = 0; i < state.length; i++) {
      state[i] = { ...state[i], status: "working" };
      setImports([...state]);
      try {
        const r = await api<{ title: string; fields: string[] }>("/api/forms/from-url", {
          method: "POST",
          body: JSON.stringify({ url: state[i].url }),
        });
        state[i] = { ...state[i], status: "done", note: `${r.title} · ${r.fields.length} questions` };
      } catch (e) {
        const detail = e instanceof Error ? e.message.replace(/^\d+ /, "") : "failed";
        let note = detail;
        try {
          note = JSON.parse(detail).detail ?? detail;
        } catch {}
        state[i] = { ...state[i], status: "error", note };
      }
      setImports([...state]);
    }
    setLinks("");
    load();
  }

  if (!staff || !session) return null;
  const ids = [...picked];

  return (
    <div className="min-h-screen bg-stone-50 text-stone-900">
      <header className="flex items-center gap-4 border-b border-stone-200 bg-white px-5 py-2.5">
        <Link href="/" className="text-xl font-bold tracking-tight">
          Bolo<span className="text-orange-600">.</span>
        </Link>
        <nav className="flex items-center gap-1 text-sm">
          <Link href="/dashboard" className="rounded-lg px-3 py-1.5 text-stone-600 hover:bg-stone-100 hover:text-stone-900">Live</Link>
          <span className="rounded-lg bg-stone-100 px-3 py-1.5 font-semibold">Forms</span>
          <Link href="/backstage" className="rounded-lg px-3 py-1.5 text-stone-600 hover:bg-stone-100 hover:text-stone-900">Backstage</Link>
        </nav>
        <span className="ml-auto text-sm font-semibold">
          {session.kind === "superadmin" ? "Bolo super-admin" : session.org_name}
        </span>
        <button
          onClick={async () => {
            await logout();
            router.push("/");
          }}
          className="inline-flex items-center gap-1.5 rounded-full border border-stone-300 px-3 py-1.5 text-sm font-medium hover:bg-stone-100"
        >
          <LogOut size={15} /> Sign out
        </button>
      </header>

      <main className="mx-auto max-w-5xl px-5 py-8">
        <div className="flex flex-wrap items-end justify-between gap-3">
          <div>
            <h1 className="text-2xl font-semibold tracking-tight">Your forms</h1>
            <p className="mt-1 text-sm text-stone-600">
              Applicants dial <b>9595</b> and say what they want, or a form&apos;s own code to come straight to it.
            </p>
          </div>
          <a
            href="#add"
            className="inline-flex items-center gap-1.5 rounded-full bg-stone-900 px-4 py-2 text-sm font-semibold text-white hover:bg-stone-700"
          >
            <Plus size={15} /> Add forms
          </a>
        </div>

        {msg ? (
          <p className={`mt-4 rounded-xl px-4 py-2.5 text-sm ${msg.error ? "bg-red-50 text-red-700" : "bg-emerald-50 text-emerald-800"}`}>
            {msg.text}
          </p>
        ) : null}

        <div className="mt-5 overflow-hidden rounded-2xl border border-stone-200 bg-white">
          <div className="flex flex-wrap items-center gap-3 border-b border-stone-100 bg-stone-50 px-4 py-2.5 text-sm">
            <label className="flex items-center gap-2">
              <input
                type="checkbox"
                checked={allPicked}
                onChange={() => setPicked(allPicked ? new Set() : new Set(forms?.map((f) => f.form_id)))}
              />
              {ids.length ? `${ids.length} selected` : "Select all"}
            </label>
            {ids.length ? (
              <span className="flex gap-2">
                <button onClick={() => setListed(ids, true)} className="rounded-lg bg-teal-700 px-3 py-1 font-semibold text-white hover:bg-teal-800">
                  Open to callers
                </button>
                <button onClick={() => setListed(ids, false)} className="rounded-lg border border-stone-300 px-3 py-1 font-semibold hover:bg-white">
                  Close
                </button>
              </span>
            ) : null}
          </div>

          {forms === null ? (
            <div className="flex items-center gap-2 px-4 py-8 text-sm text-stone-500">
              <Loader2 size={16} className="animate-spin" /> Loading
            </div>
          ) : forms.length === 0 ? (
            <p className="px-4 py-8 text-sm text-stone-600">No forms yet. Add them from links below, or dial 4444 and describe one to Bolo.</p>
          ) : (
            <ul className="divide-y divide-stone-100">
              {forms.map((f) => (
                <FormItem key={f.form_id + (f.code ?? "")} f={f} picked={picked.has(f.form_id)} onPick={() => toggle(f.form_id)}
                  onCode={(c) => saveCode(f.form_id, c)} onListed={(v) => setListed([f.form_id], v)}
                  paper={!!reader?.online} />
              ))}
            </ul>
          )}
        </div>

        {reader?.online ? (
          <section id="scan" className="mt-8 rounded-2xl border border-stone-200 bg-white p-5">
            <h2 className="flex items-center gap-2 text-lg font-semibold">
              <ScanLine size={18} /> Add a form from paper
            </h2>
            <p className="mt-1 text-sm text-stone-600">
              Photo or PDF of a blank paper form. Bolo reads its questions (PaddleOCR on {reader.gpu ?? "the OCR laptop"}) and
              makes it a phone form. Filled paper forms: use <b>Enter paper forms</b> on a form above.
            </p>
            <label className="mt-3 inline-flex cursor-pointer items-center gap-2 rounded-lg bg-stone-900 px-4 py-2 text-sm font-semibold text-white hover:bg-stone-700">
              {scan.busy ? <Loader2 size={15} className="animate-spin" /> : <Plus size={15} />} Upload a scanned blank form
              <input
                type="file"
                accept="image/*,application/pdf"
                className="sr-only"
                disabled={scan.busy}
                onChange={(e) => {
                  const f = e.target.files?.[0];
                  e.target.value = "";
                  if (f) scanBlank(f);
                }}
              />
            </label>
            {scan.note ? (
              <p className={`mt-2 text-sm ${scan.error ? "text-red-700" : "text-emerald-800"}`}>{scan.note}</p>
            ) : null}
          </section>
        ) : null}

        <section id="add" className="mt-8 rounded-2xl border border-stone-200 bg-white p-5">
          <h2 className="flex items-center gap-2 text-lg font-semibold">
            <Link2 size={18} /> Add forms from links
          </h2>
          <p className="mt-1 text-sm text-stone-600">
            Paste one or more links, one per line: Tally, Google Forms or a page that describes an application. Each becomes a
            phone form with its own code.
          </p>
          <textarea
            value={links}
            onChange={(e) => setLinks(e.target.value)}
            rows={4}
            placeholder={"https://tally.so/r/...\nhttps://forms.gle/..."}
            className="mt-3 w-full rounded-xl border border-stone-300 px-3 py-2 font-mono text-sm outline-none focus:border-teal-600"
          />
          <div className="mt-2 flex flex-wrap items-center gap-3">
            <button
              onClick={importAll}
              disabled={!links.trim() || imports.some((i) => i.status === "working")}
              className="inline-flex items-center gap-1.5 rounded-lg bg-stone-900 px-4 py-2 text-sm font-semibold text-white hover:bg-stone-700 disabled:opacity-50"
            >
              <Plus size={15} /> Add all
            </button>
            <span className="inline-flex items-center gap-1.5 text-sm text-stone-600">
              <Mic size={15} /> Or dial <b>4444</b> and describe a new form to Bolo.
            </span>
          </div>
          {imports.length ? (
            <ul className="mt-4 space-y-1.5 text-sm">
              {imports.map((i) => (
                <li key={i.url} className="flex items-start gap-2">
                  {i.status === "working" ? <Loader2 size={15} className="mt-0.5 animate-spin text-stone-500" />
                    : i.status === "done" ? <Check size={15} className="mt-0.5 text-emerald-600" />
                    : i.status === "error" ? <X size={15} className="mt-0.5 text-red-600" />
                    : <span className="mt-1.5 h-2 w-2 rounded-full bg-stone-300" />}
                  <span className="min-w-0">
                    <span className="block truncate font-mono text-xs text-stone-500">{i.url}</span>
                    {i.note ? <span className={i.status === "error" ? "text-red-700" : "text-stone-800"}>{i.note}</span> : null}
                  </span>
                </li>
              ))}
            </ul>
          ) : null}
        </section>
      </main>
    </div>
  );
}

function FormItem({ f, picked, onPick, onCode, onListed, paper }: {
  f: FormRow; picked: boolean; onPick: () => void; onCode: (c: string) => void; onListed: (v: boolean) => void;
  paper: boolean;
}) {
  const [code, setCode] = useState(f.code ?? "");
  const [sending, setSending] = useState(false);
  const dirty = code !== (f.code ?? "");
  return (
    <li className="flex flex-wrap items-center gap-3 px-4 py-3">
      <input type="checkbox" checked={picked} onChange={onPick} aria-label={`Select ${f.title}`} />
      <span className="h-2.5 w-2.5 shrink-0 rounded-full" style={{ background: f.brand.color }} />
      <div className="min-w-0 flex-1">
        <div className="truncate font-medium">{f.title}</div>
        <div className="text-xs text-stone-500">
          {f.fields} questions · <span className="capitalize">{f.category}</span>
          <a href={`${API_URL}/api/forms/${f.form_id}/pdf`} target="_blank" rel="noreferrer" className="ml-2 inline-flex items-center gap-1 hover:text-stone-800">
            <FileText size={12} /> PDF
          </a>
          <Link href={`/forms/${f.form_id}/edit`} className="ml-2 inline-flex items-center gap-1 hover:text-stone-800">
            <Pencil size={12} /> Edit questions
          </Link>
          {paper ? (
            <Link href={`/forms/${f.form_id}/paper`} className="ml-2 inline-flex items-center gap-1 hover:text-stone-800">
              <ScanLine size={12} /> Enter paper forms
            </Link>
          ) : null}
        </div>
      </div>
      <form
        className="flex items-center gap-1.5"
        onSubmit={(e) => {
          e.preventDefault();
          if (dirty) onCode(code);
        }}
      >
        <label className="flex items-center gap-1 text-xs text-stone-500" title="Callers dial this to reach the form directly">
          <Hash size={13} /> Code
        </label>
        <input
          value={code}
          onChange={(e) => setCode(e.target.value.replace(/\D/g, "").slice(0, 4))}
          inputMode="numeric"
          className="w-20 rounded-lg border border-stone-300 px-2 py-1 font-mono text-sm outline-none focus:border-teal-600"
          aria-label={`Phone code for ${f.title}`}
        />
        {dirty ? (
          <button className="rounded-lg bg-teal-700 px-2.5 py-1 text-xs font-semibold text-white hover:bg-teal-800">Save</button>
        ) : null}
      </form>
      <button
        onClick={() => onListed(!f.listed)}
        className={`rounded-full px-3 py-1 text-xs font-semibold ${f.listed ? "bg-emerald-100 text-emerald-800" : "bg-stone-200 text-stone-600"}`}
        title={f.listed ? "Open: on 9595 and the Apply page. Click to close." : "Closed to new callers. Click to open."}
      >
        {f.listed ? "Open" : "Closed"}
      </button>
      <button
        onClick={() => setSending((v) => !v)}
        aria-expanded={sending}
        className="inline-flex items-center gap-1 rounded-full bg-white px-3 py-1 text-xs font-semibold text-stone-700 ring-1 ring-stone-300 hover:bg-stone-50"
        title="Send every submitted application to your own system or a Google Sheet"
      >
        <Send size={12} /> Send to
      </button>
      {sending ? <DeliverySettings formId={f.form_id} /> : null}
    </li>
  );
}

type Delivery = { ok: boolean; status: number | null; error: string | null; attempts: number; host: string };

/** Where this form's submitted applications are sent: any https webhook, or a Google Sheet via Apps Script. */
function DeliverySettings({ formId }: { formId: string }) {
  const [url, setUrl] = useState("");
  const [saved, setSaved] = useState<string | null>(null);
  const [secret, setSecret] = useState<string | null>(null);
  const [note, setNote] = useState<{ ok: boolean; text: string } | null>(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    api<{ url: string | null }>(`/api/forms/${formId}/webhook`)
      .then((r) => {
        setSaved(r.url);
        setUrl(r.url ?? "");
      })
      .catch(() => {});
  }, [formId]);

  async function run(fn: () => Promise<void>) {
    setBusy(true);
    setNote(null);
    try {
      await fn();
    } catch (e) {
      setNote({ ok: false, text: e instanceof Error ? e.message : "Something went wrong" });
    } finally {
      setBusy(false);
    }
  }

  const save = () =>
    run(async () => {
      const r = await api<{ url: string; secret: string }>(`/api/forms/${formId}/webhook`, {
        method: "PUT",
        body: JSON.stringify({ url }),
      });
      if (r.url !== saved) setSecret(r.secret);
      setSaved(r.url);
      setNote({ ok: true, text: "Saved. Every new application on this form is sent here." });
    });
  const test = () =>
    run(async () => {
      const r = await api<Delivery>(`/api/forms/${formId}/webhook/test`, { method: "POST" });
      setNote(
        r.ok
          ? { ok: true, text: `Sample application delivered to ${r.host}.` }
          : { ok: false, text: `Not delivered to ${r.host}: ${r.error ?? "no answer"} (${r.attempts} tries).` },
      );
    });
  const remove = () =>
    run(async () => {
      await api(`/api/forms/${formId}/webhook`, { method: "DELETE" });
      setSaved(null);
      setUrl("");
      setSecret(null);
      setNote({ ok: true, text: "Stopped sending applications." });
    });

  return (
    <div className="basis-full rounded-xl bg-stone-50 p-3 text-sm">
      <form
        className="flex flex-wrap items-center gap-2"
        onSubmit={(e) => {
          e.preventDefault();
          if (url.trim()) save();
        }}
      >
        <input
          value={url}
          onChange={(e) => setUrl(e.target.value)}
          placeholder="https://your-system.example/bolo  or a Google Sheet script URL"
          className="min-w-0 flex-1 rounded-lg border border-stone-300 bg-white px-2.5 py-1.5 font-mono text-xs outline-none focus:border-teal-600"
          aria-label="Send applications to"
        />
        <button
          disabled={busy || !url.trim() || url === saved}
          className="rounded-lg bg-teal-700 px-3 py-1.5 text-xs font-semibold text-white hover:bg-teal-800 disabled:opacity-50"
        >
          Save
        </button>
        {saved ? (
          <>
            <button type="button" onClick={test} disabled={busy} className="rounded-lg bg-white px-3 py-1.5 text-xs font-semibold ring-1 ring-stone-300 hover:bg-stone-100 disabled:opacity-50">
              Send a test
            </button>
            <button type="button" onClick={remove} disabled={busy} className="rounded-lg px-2 py-1.5 text-xs font-semibold text-red-700 hover:bg-red-50 disabled:opacity-50">
              Remove
            </button>
          </>
        ) : null}
        {busy ? <Loader2 size={14} className="animate-spin text-stone-500" /> : null}
      </form>
      {note ? <p className={`mt-2 text-xs ${note.ok ? "text-emerald-800" : "text-red-700"}`}>{note.text}</p> : null}
      {secret ? (
        <p className="mt-2 text-xs text-stone-700">
          Signing secret (shown once; your system can check the <code>X-Bolo-Signature</code> header with it):{" "}
          <code className="break-all rounded bg-white px-1 py-0.5 ring-1 ring-stone-200">{secret}</code>
        </p>
      ) : null}
      <details className="mt-2 text-xs text-stone-600">
        <summary className="cursor-pointer font-semibold text-stone-700">Use a Google Sheet instead</summary>
        <ol className="mt-1.5 list-decimal space-y-0.5 pl-5">
          <li>Open your Google Sheet, then Extensions → Apps Script.</li>
          <li>
            Paste{" "}
            <a href={`${API_URL}/api/webhooks/google-sheets-script`} target="_blank" rel="noreferrer" className="font-semibold text-teal-800 underline">
              this script
            </a>{" "}
            and save.
          </li>
          <li>Deploy → New deployment → Web app; Execute as: Me; Who has access: Anyone.</li>
          <li>Copy the web app URL here, Save, then Send a test. Each application becomes a new row.</li>
        </ol>
      </details>
    </div>
  );
}
