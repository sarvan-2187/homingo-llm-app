"use client";

import { useEffect, useState } from "react";
import { FileText, Hash, ListOrdered, Languages, Mic, Phone, ShieldCheck, Smartphone, UserRoundCheck } from "lucide-react";
import { API_URL, api, langName } from "@/lib/bolo";
import { Accordion } from "@/components/Accordion";

type DirForm = {
  form_id: string;
  title: string;
  organisation: string;
  category: string;
  description: string;
  brand: { name: string; color: string; tagline: string };
  languages: string[];
  questions: string[];
  keep_ready: string[];
  menu_digit: number | null;
  code: string | null;
};
type Dir = { phone: string | null; line: string; applicant_line: string; organisation_line: string; orgs: { org_id: string; name: string; forms: DirForm[] }[] };

// Empty (as on the hosted demo, which has no voice server) hides "Call in browser".
const VOICE_URL = process.env.NEXT_PUBLIC_BOLO_VOICE_URL ?? "http://localhost:7860";

export default function Directory() {
  const [dir, setDir] = useState<Dir | null>(null);
  const [error, setError] = useState(false);

  useEffect(() => {
    api<Dir>("/api/public/directory").then(setDir).catch(() => setError(true));
  }, []);


  return (
    <section className="relative z-10 mx-auto w-full max-w-5xl px-6 pb-24">
      <div className="mb-8 flex flex-wrap justify-center gap-x-8 gap-y-3 text-white">
        <Tip Icon={Phone} title="Call the Bolo number" text={dir?.phone ?? "Number shown at the organisation's office"} />
        <Tip Icon={Hash} title={`Dial ${dir?.applicant_line ?? "9595"}, or a form's code`}
          text="Say what you want to apply for, like a delivery job. A form's own code skips that question." />
        <Tip Icon={ShieldCheck} title="Stay safe" text="Bolo never asks for money or OTPs. Only Bolo's own SMS code, if you ask to delete your data." />
      </div>

      {error ? (
        <div className="rounded-2xl bg-white p-6 text-stone-700 shadow-xl">The list could not load. Is the Bolo server running?</div>
      ) : !dir ? (
        <div className="h-48 animate-pulse rounded-2xl bg-white/40" />
      ) : (
        <div className="divide-y divide-stone-200 rounded-3xl bg-white px-6 text-stone-900 shadow-[0_20px_50px_-20px_rgba(15,23,42,0.45)] sm:px-8">
          {dir.orgs.map((o) => (
            <div key={o.org_id} className="py-7">
              <h2 className="text-2xl font-semibold tracking-tight">{o.name}</h2>
              <div className="divide-y divide-stone-100">
                {o.forms.map((f) => (
                  <FormCard key={f.form_id} f={f} phone={dir.phone} />
                ))}
              </div>
            </div>
          ))}
        </div>
      )}

      <div className="mx-auto mt-8 flex max-w-3xl items-start gap-3 text-sm text-white/90">
        <UserRoundCheck size={20} className="mt-0.5 shrink-0 text-orange-300" />
        <p>
          <b className="text-white">Helping someone apply?</b> At a CSC or a help desk, put the call on speaker and let the
          applicant answer. The receipt SMS goes to their number. To check a status later, they call again and ask
          &quot;mera application ka status?&quot;, or sign in here with their number.
        </p>
      </div>
    </section>
  );
}

function Tip({ Icon, title, text }: { Icon: typeof Phone; title: string; text: string }) {
  return (
    <div className="max-w-[16rem] text-left">
      <div className="flex items-center gap-2 text-sm font-semibold drop-shadow">
        <Icon size={16} className="text-white" /> {title}
      </div>
      <p className="mt-0.5 text-sm text-white/80">{text}</p>
    </div>
  );
}

function FormCard({ f, phone }: { f: DirForm; phone: string | null }) {
  return (
    <div className="flex flex-col py-5">
      <div className="flex items-start gap-3">
        <span className="mt-1 h-3 w-3 shrink-0 rounded-full" style={{ background: f.brand.color }} />
        <div className="min-w-0 flex-1">
          <h3 className="text-lg font-semibold leading-snug">{f.title}</h3>
          <p className="text-sm text-stone-500">{f.description || f.category}</p>
        </div>
        {f.code ? (
          <span className="shrink-0 rounded-lg bg-stone-900 px-2.5 py-1 font-mono text-sm font-semibold text-white" title="Dial this code to start this form directly">
            Dial {f.code}
          </span>
        ) : null}
      </div>
      <div className="mt-4 flex flex-wrap items-center gap-1.5 text-xs">
        <Languages size={14} className="text-stone-400" />
        {f.languages.map((l) => (
          <span key={l} className="rounded-full bg-stone-100 px-2 py-0.5 text-stone-700">{langName(l)}</span>
        ))}
      </div>
      <div className="mt-4 text-sm">
        <div className="font-semibold text-stone-800">Keep ready</div>
        <ul className="mt-1 space-y-0.5 text-stone-600">
          {f.keep_ready.map((k) => (
            <li key={k}>· {k}</li>
          ))}
        </ul>
      </div>
      <div className="mt-4">
        <Accordion title={`${f.questions.length} questions Bolo will ask`} icon={<ListOrdered size={16} className="text-teal-700" />}>
          <ol className="grid gap-1.5 text-sm text-stone-700 sm:grid-cols-2">
            {f.questions.map((q, i) => (
              <li key={q} className="flex gap-2">
                <span className="w-5 shrink-0 text-right font-mono text-xs leading-5 text-stone-400">{i + 1}</span>
                <span>{q}</span>
              </li>
            ))}
          </ol>
        </Accordion>
      </div>
      <div className="mt-5 flex flex-wrap gap-2 pt-1">
        {phone ? (
          <a href={`tel:${phone.replace(/\s/g, "")}`} className="inline-flex items-center gap-2 rounded-full bg-teal-700 px-4 py-2 text-sm font-semibold text-white hover:bg-teal-800">
            <Phone size={15} /> Call {phone}
          </a>
        ) : null}
        {VOICE_URL ? (
          <a href={`${VOICE_URL}/client/`} target="_blank" rel="noreferrer"
            className="inline-flex items-center gap-2 rounded-full border border-stone-300 px-4 py-2 text-sm font-semibold text-stone-800 hover:bg-stone-50">
            <Mic size={15} /> Call in browser
          </a>
        ) : null}
        <a href={`${API_URL}/api/forms/${f.form_id}/pdf`} target="_blank" rel="noreferrer"
          className="inline-flex items-center gap-2 rounded-full px-3 py-2 text-sm font-semibold text-stone-600 hover:bg-stone-100">
          <FileText size={15} /> Paper form
        </a>
      </div>
      {!phone ? (
        <p className="mt-2 flex items-center gap-1.5 text-xs text-stone-500">
          <Smartphone size={13} /> Phone number appears here once the line is connected (BOLO_PHONE).
        </p>
      ) : null}
    </div>
  );
}
