"use client";

import { useCallback, useEffect, useState, type ReactNode } from "react";
import { BookOpen, FileText, Globe, Keyboard, Link2, Loader2, PhoneCall, Radar, X } from "lucide-react";
import { API_URL, api } from "@/lib/bolo";

type FormInfo = {
  form_id: string;
  title: string;
  organisation: string;
  category: string;
  brand: { name: string; color: string };
  fields: number;
  org_id?: string;
  listed?: boolean;
  active?: boolean;
};
type Target = { kind: string; allow_submit: boolean };
type OlostepStatus = { configured: boolean; requests_made: number; keys: number; keys_usable: number; active_key: number };

const LANGS: [string, string][] = [
  ["ask", "Caller chooses"],
  ["hi", "Hindi"],
  ["hi-Latn", "Hinglish"],
  ["ta", "Tamil"],
  ["ta-Latn", "Tanglish"],
  ["te", "Telugu"],
  ["kn", "Kannada"],
  ["ml", "Malayalam"],
  ["en", "English"],
];

const plural = (n: number, word: string) => `${n} ${word}${n === 1 ? "" : "s"}`;

function Section({ title, hint, children }: { title: string; hint?: string; children: ReactNode }) {
  return (
    <section className="border-b border-stone-100 px-6 py-5">
      <h3 className="text-sm font-semibold text-stone-900">{title}</h3>
      {hint && <p className="mt-0.5 text-xs text-stone-500">{hint}</p>}
      <div className="mt-3">{children}</div>
    </section>
  );
}

function Switch({ checked, onChange, label }: { checked: boolean; onChange: (v: boolean) => void; label: string }) {
  return (
    <button
      type="button"
      role="switch"
      aria-checked={checked}
      aria-label={label}
      onClick={() => onChange(!checked)}
      className={`relative h-6 w-11 shrink-0 rounded-full transition ${checked ? "bg-teal-700" : "bg-stone-300"}`}
    >
      <span
        className={`absolute top-0.5 h-5 w-5 rounded-full bg-white shadow transition-all ${checked ? "left-[22px]" : "left-0.5"}`}
      />
    </button>
  );
}

/** Everything about the phone line, in one slide-over panel: form, language, real-form typing, imports, website. */
export default function LineSettings({
  open,
  onClose,
  superadmin = false,
}: {
  open: boolean;
  onClose: () => void;
  superadmin?: boolean;
}) {
  const [forms, setForms] = useState<FormInfo[]>([]);
  const [activeId, setActiveId] = useState("");
  const [picked, setPicked] = useState("");
  const [lang, setLang] = useState("");
  const [info, setInfo] = useState<{
    id: string;
    target: Target | null;
    kb: { pages: number; passages: number } | null;
  } | null>(null);
  const [olostep, setOlostep] = useState<OlostepStatus | null>(null);
  const [url, setUrl] = useState("");
  const [watchUrl, setWatchUrl] = useState("");
  const [msg, setMsg] = useState<{ text: string; error?: boolean } | null>(null);
  const [busy, setBusy] = useState<string | null>(null);

  // The form this panel manages: picked by staff, else the line's form if it is theirs, else their first form.
  const selId =
    picked ||
    (forms.some((f) => f.form_id === activeId) ? activeId : "") ||
    (forms[0]?.form_id ?? "");

  const load = useCallback(() => {
    api<FormInfo[]>("/api/forms").then(setForms).catch(() => {});
    api<{ language: string }>("/api/active-language").then((r) => setLang(r.language)).catch(() => {});
    api<OlostepStatus>("/api/olostep").then(setOlostep).catch(() => {});
    api<{ form_id: string }>("/api/active-form")
      .then((a) => setActiveId(a.form_id))
      .catch(() => {});
  }, []);

  useEffect(() => {
    if (!open || !selId || selId.startsWith("__")) return;
    let live = true;
    Promise.all([
      api<{ target?: Target | null }>(`/api/forms/${selId}`).catch(() => null),
      api<{ pages: number; passages: number }>(`/api/forms/${selId}/knowledge`).catch(() => null),
    ]).then(([f, k]) => live && setInfo({ id: selId, target: f?.target ?? null, kb: k }));
    return () => {
      live = false;
    };
  }, [open, selId, forms]);
  const target = info?.id === selId ? info.target : null;
  const kb = info?.id === selId ? info.kb : null;

  useEffect(() => {
    if (open) load();
  }, [open, load]);

  useEffect(() => {
    if (!open) return;
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && onClose();
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [open, onClose]);

  const run = async (label: string, fn: () => Promise<string>) => {
    setBusy(label);
    setMsg(null);
    try {
      setMsg({ text: await fn() });
    } catch (e) {
      setMsg({ text: String(e).replace(/^Error: \d+ /, "").slice(0, 200), error: true });
    } finally {
      setBusy(null);
      load();
    }
  };

  if (!open) return null;
  const active = forms.find((f) => f.form_id === activeId);
  const isForm = selId && !selId.startsWith("__");
  const sel = forms.find((f) => f.form_id === selId);

  return (
    <div className="fixed inset-0 z-50 flex justify-end">
      <button aria-label="Close line settings" onClick={onClose} className="absolute inset-0 bg-stone-900/30" />
      <aside
        role="dialog"
        aria-label="Line settings"
        className="animate-rise relative flex h-full w-full max-w-md flex-col bg-white shadow-2xl"
      >
        <header className="flex items-center justify-between border-b border-stone-200 px-6 py-4">
          <div>
            <h2 className="text-lg font-semibold">Line settings</h2>
            <p className="text-xs text-stone-500">What callers hear and fill when they phone Bolo</p>
          </div>
          <button onClick={onClose} aria-label="Close" className="rounded-full p-2 text-stone-500 hover:bg-stone-100">
            <X size={18} />
          </button>
        </header>

        <div className="min-h-0 flex-1 overflow-y-auto">
          {superadmin ? (
            <>
          <Section title="Shared Bolo line" hint="Only the Bolo super-admin changes what the shared number does.">
            <label htmlFor="line-form" className="sr-only">
              Form callers fill
            </label>
            <select
              id="line-form"
              value={activeId}
              onChange={(e) =>
                run("Switching form", async () => {
                  await api("/api/active-form", { method: "PUT", body: JSON.stringify({ form_id: e.target.value }) });
                  return "The phone line now asks this form.";
                })
              }
              className="w-full rounded-xl border border-stone-300 bg-white px-3 py-2.5 text-sm"
            >
              {forms.map((f) => (
                <option key={f.form_id} value={f.form_id}>
                  {f.title}
                  {f.organisation && f.organisation !== f.title ? ` · ${f.organisation}` : ""}
                </option>
              ))}
              <option value="__menu__">Menu: callers pick any open form (voice or keypad)</option>
              <option value="__builder__">New form by voice (describe it on a call)</option>
            </select>
            {active && (
              <div className="mt-2 flex items-center gap-2 text-xs text-stone-500">
                <span className="h-2.5 w-2.5 rounded-full" style={{ background: active.brand.color }} />
                <span className="capitalize">{active.category}</span> · {plural(active.fields, "question")}
                <a
                  href={`${API_URL}/api/forms/${active.form_id}/pdf`}
                  target="_blank"
                  rel="noreferrer"
                  className="ml-auto inline-flex items-center gap-1 text-stone-600 hover:text-stone-900"
                >
                  <FileText size={13} /> Blank PDF
                </a>
              </div>
            )}
          </Section>

          <Section
            title="Call language"
            hint="Pick a language to fix it: every call stays in it from start to end. Caller chooses: they pick at the start (keypad 1-8), and it changes only if they ask for another language by name."
          >
            <div className="grid grid-cols-3 gap-2" role="radiogroup" aria-label="Call language">
              {LANGS.map(([v, label]) => (
                <button
                  key={v}
                  role="radio"
                  aria-checked={lang === v}
                  onClick={() =>
                    run("Saving", async () => {
                      const r = await api<{ language: string }>("/api/active-language", {
                        method: "PUT",
                        body: JSON.stringify({ language: v }),
                      });
                      setLang(r.language);
                      return v === "ask" ? "Callers pick their language at the start." : `Every call is now in ${label}.`;
                    })
                  }
                  className={`rounded-xl border px-2 py-2 text-sm ${
                    lang === v
                      ? "border-teal-700 bg-teal-50 font-semibold text-teal-900"
                      : "border-stone-200 text-stone-700 hover:border-stone-400"
                  }`}
                >
                  {label}
                </button>
              ))}
            </div>
          </Section>

            </>
          ) : null}

          <Section
            title={superadmin ? "Forms" : "Your forms"}
            hint="Open forms appear on the Bolo menu and on the public Apply page. Pick one to manage it below."
          >
            {forms.length === 0 ? (
              <p className="text-sm text-stone-500">No forms yet. Add one from a link below.</p>
            ) : (
              <ul className="divide-y divide-stone-100 rounded-xl border border-stone-200">
                {forms.map((f) => (
                  <li key={f.form_id} className={`flex items-center gap-3 px-3 py-2.5 ${f.form_id === selId ? "bg-teal-50/60" : ""}`}>
                    <button onClick={() => setPicked(f.form_id)} className="min-w-0 flex-1 text-left">
                      <div className="truncate text-sm font-medium text-stone-900">{f.title}</div>
                      <div className="text-xs text-stone-500">
                        {plural(f.fields, "question")}
                        {f.form_id === activeId ? " · on the line now" : ""}
                      </div>
                    </button>
                    <span className="text-xs text-stone-500">{f.listed === false ? "Closed" : "Open"}</span>
                    <Switch
                      checked={f.listed !== false}
                      label={`Open ${f.title} to callers`}
                      onChange={(v) =>
                        run("Saving", async () => {
                          await api(`/api/forms/${f.form_id}/listed`, { method: "PUT", body: JSON.stringify({ listed: v }) });
                          return v ? `${f.title} is open on the menu and Apply page.` : `${f.title} is closed to new callers.`;
                        })
                      }
                    />
                  </li>
                ))}
              </ul>
            )}
            {sel ? (
              <a
                href={`${API_URL}/api/forms/${sel.form_id}/pdf`}
                target="_blank"
                rel="noreferrer"
                className="mt-2 inline-flex items-center gap-1 text-xs text-stone-600 hover:text-stone-900"
              >
                <FileText size={13} /> Blank PDF of {sel.title}
              </a>
            ) : null}
          </Section>

          {target && (
            <Section title="Real web form">
              <div className="rounded-xl bg-sky-50 p-4">
                <div className="flex items-start gap-3">
                  <Keyboard size={18} className="mt-0.5 shrink-0 text-sky-700" />
                  <p className="text-sm text-sky-950">
                    Answers are typed live into the {target.kind === "google" ? "Google" : "Tally"} form while the
                    caller talks. Run the filler on the laptop that shows it.
                  </p>
                </div>
                <div className="mt-4 flex items-center justify-between gap-4 border-t border-sky-100 pt-3">
                  <div>
                    <div className="text-sm font-medium text-stone-900">Press Submit at the end</div>
                    <div className="text-xs text-stone-500">Only for forms you own</div>
                  </div>
                  <Switch
                    label="Press Submit at the end"
                    checked={target.allow_submit}
                    onChange={(v) =>
                      run("Saving", async () => {
                        await api(`/api/forms/${selId}/target`, {
                          method: "PUT",
                          body: JSON.stringify({ allow_submit: v }),
                        });
                        return v ? "Bolo will press Submit at the end of a call." : "Submit is off: Bolo fills the form and stops.";
                      })
                    }
                  />
                </div>
              </div>
            </Section>
          )}

          <Section
            title="Add a form from a link"
            hint="Tally or Google Forms: typed live into the real form. Any other page: Bolo builds the questions with Olostep."
          >
            <form
              className="flex gap-2"
              onSubmit={(e) => {
                e.preventDefault();
                run("Importing", async () => {
                  const r = await api<{ title: string; fields: string[]; typing?: boolean; skipped?: string[] }>(
                    "/api/forms/from-url",
                    { method: "POST", body: JSON.stringify({ url }) },
                  );
                  setUrl("");
                  return (
                    `${r.title}: ${plural(r.fields.length, "question")}, now on the phone line.` +
                    (r.typing ? " Live typing on, Submit off." : "") +
                    (r.skipped?.length ? ` Left for the applicant: ${r.skipped.join(", ")}.` : "")
                  );
                });
              }}
            >
              <label htmlFor="import-url" className="sr-only">
                Form link
              </label>
              <input
                id="import-url"
                value={url}
                onChange={(e) => setUrl(e.target.value)}
                placeholder="https://tally.so/r/..."
                className="min-w-0 flex-1 rounded-xl border border-stone-300 px-3 py-2.5 text-sm"
              />
              <button
                disabled={!!busy || !url}
                className="inline-flex items-center gap-1.5 rounded-xl bg-stone-900 px-4 text-sm font-semibold text-white disabled:opacity-40"
              >
                <Link2 size={15} /> Import
              </button>
            </form>
            <p className="mt-2 text-xs text-stone-400">Only use pages your organisation owns or may use.</p>
          </Section>

          {isForm && (
            <Section title="Website" hint="Olostep reads the organisation's site so Bolo can answer caller questions.">
              <div className="flex items-center justify-between gap-3 rounded-xl border border-stone-200 px-4 py-3">
                <span className="inline-flex items-center gap-2 text-sm text-stone-700">
                  <BookOpen size={15} className="text-teal-700" />
                  {kb?.pages ? `${plural(kb.pages, "page")}, ${plural(kb.passages, "fact")} learned` : "Nothing learned yet"}
                </span>
                <button
                  disabled={!!busy}
                  onClick={() =>
                    run("Learning", async () => {
                      const r = await api<{ pages: number; passages: number }>(`/api/forms/${selId}/learn`, {
                        method: "POST",
                        body: "{}",
                      });
                      return `Learned ${plural(r.passages, "fact")} from ${plural(r.pages, "page")}.`;
                    })
                  }
                  className="rounded-lg border border-stone-300 px-3 py-1.5 text-sm font-medium hover:bg-stone-50 disabled:opacity-40"
                >
                  {kb?.pages ? "Refresh" : "Learn"}
                </button>
              </div>
              <form
                className="mt-3 flex gap-2"
                onSubmit={(e) => {
                  e.preventDefault();
                  run("Checking openings", async () => {
                    if (watchUrl)
                      await api(`/api/forms/${selId}/watch`, { method: "PUT", body: JSON.stringify({ url: watchUrl }) });
                    const r = await api<{ new: number; alerts: number; baseline?: number }>(
                      `/api/forms/${selId}/watch/check`,
                      { method: "POST" },
                    );
                    return r.baseline !== undefined
                      ? `First check: ${plural(r.baseline, "opening")} recorded. New ones will alert applicants.`
                      : `${plural(r.new, "new opening")}, ${plural(r.alerts, "applicant")} alerted.`;
                  });
                }}
              >
                <label htmlFor="watch-url" className="sr-only">
                  Openings page to watch
                </label>
                <input
                  id="watch-url"
                  value={watchUrl}
                  onChange={(e) => setWatchUrl(e.target.value)}
                  placeholder="Openings page to watch"
                  className="min-w-0 flex-1 rounded-xl border border-stone-300 px-3 py-2.5 text-sm"
                />
                <button
                  disabled={!!busy}
                  className="inline-flex items-center gap-1.5 rounded-xl border border-stone-300 px-4 text-sm font-medium hover:bg-stone-50 disabled:opacity-40"
                >
                  <Radar size={15} /> Check
                </button>
              </form>
            </Section>
          )}
        </div>

        <footer className="border-t border-stone-200 px-6 py-3">
          {busy ? (
            <div className="flex items-center gap-2 text-sm text-stone-600">
              <Loader2 size={15} className="animate-spin" /> {busy}...
            </div>
          ) : msg ? (
            <div className={`text-sm ${msg.error ? "text-red-700" : "text-emerald-800"}`}>{msg.text}</div>
          ) : (
            <div className="flex items-center gap-3 text-xs text-stone-500">
              <span className="inline-flex items-center gap-1">
                <PhoneCall size={13} /> Changes apply to the next call
              </span>
              <span className="ml-auto inline-flex items-center gap-1">
                <Globe size={13} />
                {olostep?.configured
                  ? `Olostep: ${olostep.requests_made} requests · key ${olostep.active_key}/${olostep.keys}`
                  : "Olostep key missing"}
              </span>
            </div>
          )}
        </footer>
      </aside>
    </div>
  );
}
