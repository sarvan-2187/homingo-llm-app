"use client";

import { useEffect, useMemo, useState } from "react";
import Link from "next/link";
import { useParams } from "next/navigation";
import { ArrowDown, ArrowLeft, ArrowUp, Check, Loader2, Plus, Trash2 } from "lucide-react";
import { api, ApiError } from "@/lib/bolo";
import { isStaff, useSession } from "@/lib/auth";

type FieldType = "text" | "date" | "phone" | "number" | "choice" | "digits" | "email";

type Field = {
  id: string;
  label: string;
  type: FieldType;
  required?: boolean;
  help?: string | null;
  options?: string[] | null;
  length?: number | null;
  min?: number | null;
  max?: number | null;
  when?: "past" | "future" | "any";
  show_if?: { field: string; in: string[] } | null;
  [key: string]: unknown; // verify_web, lookup ... kept as they are
};

type Form = {
  form_id: string;
  title: string;
  intro: string;
  description: string;
  documents: { type: string; verify: string[]; accept: string[] }[];
  target: unknown;
  fields: Field[];
};

type Row = Field & { _key: number; _idTouched: boolean };

const TYPES: [FieldType, string][] = [
  ["text", "Words"],
  ["choice", "Choose one"],
  ["number", "Number"],
  ["digits", "Digits (PIN, last 4)"],
  ["phone", "Phone number"],
  ["date", "Date"],
  ["email", "Email"],
];

const slug = (s: string) =>
  s
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, "_")
    .replace(/^_+|_+$/g, "")
    .replace(/^(\d)/, "q_$1")
    .slice(0, 40) || "question";

let nextKey = 1;
const toRow = (f: Field): Row => ({ ...f, _key: nextKey++, _idTouched: true });

/** Edit a form's questions: wording, type, order, options and "ask only if" conditions. */
export default function FormEditor() {
  const { id } = useParams<{ id: string }>();
  const session = useSession();
  const [form, setForm] = useState<Form | null>(null);
  const [rows, setRows] = useState<Row[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [saved, setSaved] = useState(false);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    api<Form>(`/api/forms/${id}`)
      .then((f) => {
        setForm(f);
        setRows(f.fields.map(toRow));
      })
      .catch(() => setError("Could not load this form."));
  }, [id]);

  const badRow = useMemo(() => {
    const m = error?.match(/^Question (\d+)/);
    return m ? Number(m[1]) - 1 : null;
  }, [error]);

  if (session && !isStaff(session)) {
    return <p className="p-8 text-stone-600">Sign in as organisation staff to edit forms.</p>;
  }
  if (!form) {
    return (
      <div className="flex items-center gap-2 p-8 text-stone-600">
        {error ?? (
          <>
            <Loader2 size={16} className="animate-spin" /> Loading form…
          </>
        )}
      </div>
    );
  }

  const update = (i: number, patch: Partial<Row>) => {
    setSaved(false);
    setRows((rs) => rs.map((r, j) => (j === i ? { ...r, ...patch } : r)));
  };
  const move = (i: number, d: -1 | 1) => {
    setSaved(false);
    setRows((rs) => {
      const out = [...rs];
      [out[i], out[i + d]] = [out[i + d], out[i]];
      return out;
    });
  };
  const remove = (i: number) => {
    setSaved(false);
    setRows((rs) => rs.filter((_, j) => j !== i));
  };
  const add = () => {
    setSaved(false);
    setRows((rs) => [...rs, { id: "", label: "", type: "text", required: true, _key: nextKey++, _idTouched: false }]);
  };

  async function save() {
    if (!form) return;
    setBusy(true);
    setError(null);
    try {
      const fields = rows.map((r) => {
        const { _key, _idTouched, ...f } = r;
        void _key;
        void _idTouched;
        const out: Field = { ...f, id: f.id || slug(f.label) };
        if (out.type !== "choice") delete out.options;
        if (!out.show_if?.field) delete out.show_if;
        return out;
      });
      const r = await api<Form>(`/api/forms/${form.form_id}`, {
        method: "PUT",
        body: JSON.stringify({
          title: form.title,
          intro: form.intro,
          description: form.description,
          documents: form.documents,
          fields,
        }),
      });
      setForm(r);
      setRows(r.fields.map(toRow));
      setSaved(true);
    } catch (e) {
      if (e instanceof ApiError) {
        const body = e.message.replace(/^\d+ /, "");
        try {
          const detail = JSON.parse(body).detail;
          setError(typeof detail === "string" ? detail : "Some answers are not valid. Check every question.");
        } catch {
          setError(body);
        }
      } else setError("Could not save. Check your connection.");
    } finally {
      setBusy(false);
    }
  }

  const input = "w-full rounded-lg border border-stone-300 bg-white px-2.5 py-1.5 text-sm outline-none focus:border-teal-600";

  return (
    <div className="mx-auto max-w-4xl px-4 py-6">
      <Link href="/forms" className="inline-flex items-center gap-1 text-sm text-stone-600 hover:text-stone-900">
        <ArrowLeft size={15} /> Forms
      </Link>
      <h1 className="mt-2 text-2xl font-bold text-stone-900">Edit questions</h1>
      <p className="mt-1 text-sm text-stone-600">
        Bolo asks these on the phone, in this order. Calls already running keep the questions they started with.
      </p>
      {form.target ? (
        <p className="mt-3 rounded-lg bg-amber-50 px-3 py-2 text-sm text-amber-900">
          This form mirrors a real web form that Bolo types into. You can change wording, help and &quot;required&quot; here;
          to add or remove questions, change the web form and import it again.
        </p>
      ) : null}

      <section className="mt-5 space-y-3 rounded-2xl border border-stone-200 bg-white p-4">
        <label className="block text-sm font-semibold text-stone-800">
          Title
          <input className={`${input} mt-1`} value={form.title} onChange={(e) => setForm({ ...form, title: e.target.value })} />
        </label>
        <label className="block text-sm font-semibold text-stone-800">
          What Bolo says this call is for
          <textarea
            rows={2}
            className={`${input} mt-1`}
            value={form.intro}
            onChange={(e) => setForm({ ...form, intro: e.target.value })}
          />
        </label>
        <label className="block text-sm font-semibold text-stone-800">
          Description on the printed form
          <textarea
            rows={2}
            className={`${input} mt-1`}
            value={form.description}
            onChange={(e) => setForm({ ...form, description: e.target.value })}
          />
        </label>
      </section>

      <ol className="mt-5 space-y-3">
        {rows.map((r, i) => {
          const earlier = rows.slice(0, i).filter((x) => x.id || x.label);
          const parent = earlier.find((x) => (x.id || slug(x.label)) === r.show_if?.field);
          return (
            <li
              key={r._key}
              className={`rounded-2xl border bg-white p-4 ${badRow === i ? "border-red-400 ring-2 ring-red-100" : "border-stone-200"}`}
            >
              <div className="flex items-start gap-3">
                <span className="mt-1.5 w-6 shrink-0 text-right font-mono text-sm text-stone-500">{i + 1}</span>
                <div className="min-w-0 flex-1 space-y-2">
                  <input
                    className={`${input} font-medium`}
                    placeholder="Question, e.g. What is your full name?"
                    aria-label={`Question ${i + 1}`}
                    value={r.label}
                    onChange={(e) =>
                      update(i, { label: e.target.value, ...(r._idTouched ? {} : { id: slug(e.target.value) }) })
                    }
                  />
                  <div className="flex flex-wrap items-center gap-2 text-sm">
                    <select
                      className="rounded-lg border border-stone-300 bg-white px-2 py-1.5"
                      value={r.type}
                      aria-label="Answer type"
                      onChange={(e) => update(i, { type: e.target.value as FieldType })}
                    >
                      {TYPES.map(([v, label]) => (
                        <option key={v} value={v}>
                          {label}
                        </option>
                      ))}
                    </select>
                    <label className="inline-flex items-center gap-1.5 text-stone-700">
                      <input
                        type="checkbox"
                        checked={r.required !== false}
                        onChange={(e) => update(i, { required: e.target.checked })}
                      />
                      Required
                    </label>
                    <label className="inline-flex items-center gap-1.5 text-xs text-stone-500">
                      id
                      <input
                        className="w-40 rounded-md border border-stone-300 px-1.5 py-1 font-mono text-xs"
                        value={r.id}
                        onChange={(e) => update(i, { id: e.target.value, _idTouched: true })}
                      />
                    </label>
                  </div>
                  {r.type === "choice" ? (
                    <input
                      className={input}
                      placeholder="Options, separated by commas: yes, no"
                      aria-label="Options"
                      value={(r.options ?? []).join(", ")}
                      onChange={(e) => update(i, { options: e.target.value.split(",").map((o) => o.trimStart()) })}
                      onBlur={() => update(i, { options: (r.options ?? []).map((o) => o.trim()).filter(Boolean) })}
                    />
                  ) : null}
                  {r.type === "digits" ? (
                    <label className="inline-flex items-center gap-2 text-sm text-stone-700">
                      Exactly
                      <input
                        type="number"
                        min={1}
                        max={32}
                        className="w-20 rounded-lg border border-stone-300 px-2 py-1"
                        value={r.length ?? ""}
                        onChange={(e) => update(i, { length: e.target.value ? Number(e.target.value) : null })}
                      />
                      digits
                    </label>
                  ) : null}
                  {r.type === "number" ? (
                    <div className="flex items-center gap-2 text-sm text-stone-700">
                      Between
                      <input
                        type="number"
                        aria-label="Smallest"
                        className="w-28 rounded-lg border border-stone-300 px-2 py-1"
                        value={r.min ?? ""}
                        onChange={(e) => update(i, { min: e.target.value === "" ? null : Number(e.target.value) })}
                      />
                      and
                      <input
                        type="number"
                        aria-label="Largest"
                        className="w-28 rounded-lg border border-stone-300 px-2 py-1"
                        value={r.max ?? ""}
                        onChange={(e) => update(i, { max: e.target.value === "" ? null : Number(e.target.value) })}
                      />
                    </div>
                  ) : null}
                  {r.type === "date" ? (
                    <select
                      className="rounded-lg border border-stone-300 bg-white px-2 py-1.5 text-sm"
                      aria-label="Which dates"
                      value={r.when ?? "past"}
                      onChange={(e) => update(i, { when: e.target.value as Field["when"] })}
                    >
                      <option value="past">A past date (birth date)</option>
                      <option value="future">A future date (booking)</option>
                      <option value="any">Any date</option>
                    </select>
                  ) : null}
                  <input
                    className={`${input} text-stone-700`}
                    placeholder="Help Bolo gives if the caller asks what this means (optional)"
                    aria-label="Help"
                    value={r.help ?? ""}
                    onChange={(e) => update(i, { help: e.target.value || null })}
                  />
                  {i > 0 ? (
                    <div className="flex flex-wrap items-center gap-2 text-sm text-stone-700">
                      Ask only if
                      <select
                        className="rounded-lg border border-stone-300 bg-white px-2 py-1.5"
                        aria-label="Ask only if question"
                        value={r.show_if?.field ?? ""}
                        onChange={(e) =>
                          update(i, { show_if: e.target.value ? { field: e.target.value, in: [] } : null })
                        }
                      >
                        <option value="">always ask</option>
                        {earlier.map((x) => (
                          <option key={x._key} value={x.id || slug(x.label)}>
                            {x.label || x.id}
                          </option>
                        ))}
                      </select>
                      {r.show_if?.field ? (
                        parent?.type === "choice" ? (
                          (parent.options ?? []).map((o) => (
                            <label key={o} className="inline-flex items-center gap-1">
                              <input
                                type="checkbox"
                                checked={r.show_if?.in.includes(o) ?? false}
                                onChange={(e) =>
                                  update(i, {
                                    show_if: {
                                      field: r.show_if!.field,
                                      in: e.target.checked
                                        ? [...(r.show_if?.in ?? []), o]
                                        : (r.show_if?.in ?? []).filter((v) => v !== o),
                                    },
                                  })
                                }
                              />
                              {o}
                            </label>
                          ))
                        ) : (
                          <input
                            className="w-56 rounded-lg border border-stone-300 px-2 py-1"
                            placeholder="answer is (comma separated)"
                            value={r.show_if.in.join(", ")}
                            onChange={(e) =>
                              update(i, {
                                show_if: { field: r.show_if!.field, in: e.target.value.split(",").map((v) => v.trim()) },
                              })
                            }
                          />
                        )
                      ) : null}
                    </div>
                  ) : null}
                </div>
                <div className="flex shrink-0 flex-col gap-1">
                  <button
                    onClick={() => move(i, -1)}
                    disabled={i === 0}
                    aria-label="Move up"
                    className="rounded-md p-1 text-stone-500 hover:bg-stone-100 disabled:opacity-30"
                  >
                    <ArrowUp size={16} />
                  </button>
                  <button
                    onClick={() => move(i, 1)}
                    disabled={i === rows.length - 1}
                    aria-label="Move down"
                    className="rounded-md p-1 text-stone-500 hover:bg-stone-100 disabled:opacity-30"
                  >
                    <ArrowDown size={16} />
                  </button>
                  <button
                    onClick={() => remove(i)}
                    aria-label="Delete question"
                    className="rounded-md p-1 text-red-600 hover:bg-red-50"
                  >
                    <Trash2 size={16} />
                  </button>
                </div>
              </div>
            </li>
          );
        })}
      </ol>

      <div className="sticky bottom-0 mt-4 flex flex-wrap items-center gap-3 border-t border-stone-200 bg-stone-50/95 py-3 backdrop-blur">
        <button
          onClick={add}
          className="inline-flex items-center gap-1.5 rounded-lg bg-white px-3 py-2 text-sm font-semibold text-stone-800 ring-1 ring-stone-300 hover:bg-stone-100"
        >
          <Plus size={15} /> Add question
        </button>
        <button
          onClick={save}
          disabled={busy}
          className="inline-flex items-center gap-1.5 rounded-lg bg-teal-700 px-4 py-2 text-sm font-semibold text-white hover:bg-teal-800 disabled:opacity-50"
        >
          {busy ? <Loader2 size={15} className="animate-spin" /> : <Check size={15} />} Save
        </button>
        {saved ? <span className="text-sm text-emerald-800">Saved. New calls use these questions.</span> : null}
        {error ? (
          <span role="alert" className="text-sm text-red-700">
            {error}
          </span>
        ) : null}
      </div>
    </div>
  );
}
