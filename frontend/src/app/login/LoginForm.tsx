"use client";

import { useEffect, useState } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import { Building2, KeyRound, Loader2, Phone, Sparkles, UserRound } from "lucide-react";
import { api } from "@/lib/bolo";
import { applicantLogin, sendCode, staffLogin, type DemoAccounts } from "@/lib/auth";

type Tab = "applicant" | "org";

const input =
  "w-full rounded-xl border border-stone-300 bg-white px-3 py-2.5 text-stone-900 outline-none focus:border-teal-600 focus:ring-2 focus:ring-teal-600/20";
const primary =
  "inline-flex w-full items-center justify-center gap-2 rounded-xl bg-stone-900 px-4 py-2.5 font-semibold text-white hover:bg-stone-700 disabled:opacity-50";

export default function LoginForm() {
  const params = useSearchParams();
  const router = useRouter();
  const [tab, setTab] = useState<Tab>(params.get("tab") === "org" ? "org" : "applicant");
  const [demo, setDemo] = useState<DemoAccounts | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [phone, setPhone] = useState("");
  const [code, setCode] = useState("");
  const [codeSent, setCodeSent] = useState<null | { demo: boolean }>(null);

  useEffect(() => {
    api<DemoAccounts>("/api/auth/demo").then(setDemo).catch(() => setDemo(null));
  }, []);

  async function run(fn: () => Promise<void>) {
    setBusy(true);
    setError(null);
    try {
      await fn();
    } catch (e) {
      setError(e instanceof Error ? e.message : "Something went wrong");
    } finally {
      setBusy(false);
    }
  }

  const signInStaff = (e = email, p = password) =>
    run(async () => {
      await staffLogin(e, p);
      router.push(params.get("next") ?? "/dashboard");
    });

  const askCode = (p = phone) =>
    run(async () => {
      const r = await sendCode(p);
      setCodeSent({ demo: r.demo });
    });

  const signInApplicant = (p = phone, c = code) =>
    run(async () => {
      await applicantLogin(p, c);
      router.push("/me");
    });

  return (
    <div className="mt-6 rounded-2xl bg-white p-6 shadow-2xl">
      <div role="tablist" className="grid grid-cols-2 gap-1 rounded-xl bg-stone-100 p-1 text-sm font-semibold">
        {(
          [
            ["applicant", "Applicant", UserRound],
            ["org", "Organisation", Building2],
          ] as const
        ).map(([id, label, Icon]) => (
          <button
            key={id}
            role="tab"
            aria-selected={tab === id}
            onClick={() => {
              setTab(id);
              setError(null);
            }}
            className={`flex items-center justify-center gap-2 rounded-lg px-3 py-2 ${
              tab === id ? "bg-white text-stone-900 shadow-sm" : "text-stone-500 hover:text-stone-800"
            }`}
          >
            <Icon size={16} /> {label}
          </button>
        ))}
      </div>

      {tab === "applicant" ? (
        <div className="mt-5 space-y-3">
          <p className="text-sm text-stone-600">
            See your applications, their status and receipts. No smartphone? Call the Bolo number and ask
            &quot;mera application ka status?&quot;. It works the same by voice.
          </p>
          <label className="block text-sm font-medium text-stone-700">
            Mobile number
            <div className="relative mt-1">
              <Phone size={16} className="absolute left-3 top-3 text-stone-400" />
              <input
                className={`${input} pl-9`}
                inputMode="tel"
                autoComplete="tel"
                placeholder="10-digit mobile number"
                value={phone}
                onChange={(e) => setPhone(e.target.value)}
              />
            </div>
          </label>
          {!codeSent ? (
            <button className={primary} disabled={busy || phone.replace(/\D/g, "").length < 10} onClick={() => askCode()}>
              {busy ? <Loader2 size={16} className="animate-spin" /> : null} Send code by SMS
            </button>
          ) : (
            <>
              <p className="text-sm text-stone-600">
                {codeSent.demo ? "Demo number: use the demo code below." : "We sent a 6-digit code by SMS. It works for 5 minutes."}{" "}
                Bolo never asks for money or OTPs on a call.
              </p>
              <label className="block text-sm font-medium text-stone-700">
                Code
                <div className="relative mt-1">
                  <KeyRound size={16} className="absolute left-3 top-3 text-stone-400" />
                  <input
                    className={`${input} pl-9 tracking-widest`}
                    inputMode="numeric"
                    autoComplete="one-time-code"
                    maxLength={6}
                    value={code}
                    onChange={(e) => setCode(e.target.value.replace(/\D/g, ""))}
                  />
                </div>
              </label>
              <button className={primary} disabled={busy || code.length !== 6} onClick={() => signInApplicant()}>
                {busy ? <Loader2 size={16} className="animate-spin" /> : null} Sign in
              </button>
            </>
          )}
          {demo ? (
            <DemoBox>
              {demo.applicants.map((n) => (
                <DemoRow
                  key={n}
                  label={`+91 ${n.slice(0, 5)} ${n.slice(5)}`}
                  hint={`code ${demo.code}`}
                  onUse={() => {
                    setPhone(n);
                    setCode(demo.code);
                    setCodeSent({ demo: true });
                    signInApplicant(n, demo.code);
                  }}
                />
              ))}
            </DemoBox>
          ) : null}
        </div>
      ) : (
        <form
          className="mt-5 space-y-3"
          onSubmit={(e) => {
            e.preventDefault();
            signInStaff();
          }}
        >
          <p className="text-sm text-stone-600">Staff see only their own organisation&apos;s forms and applicants.</p>
          <label className="block text-sm font-medium text-stone-700">
            Work email
            <input className={`${input} mt-1`} type="email" autoComplete="username" value={email}
              onChange={(e) => setEmail(e.target.value)} />
          </label>
          <label className="block text-sm font-medium text-stone-700">
            Password
            <input className={`${input} mt-1`} type="password" autoComplete="current-password" value={password}
              onChange={(e) => setPassword(e.target.value)} />
          </label>
          <button className={primary} disabled={busy || !email || !password} type="submit">
            {busy ? <Loader2 size={16} className="animate-spin" /> : null} Sign in
          </button>
          {demo ? (
            <DemoBox>
              {demo.staff.map((s) => (
                <DemoRow
                  key={s.email}
                  label={s.role === "superadmin" ? "Bolo super-admin" : s.org_name}
                  hint={s.email}
                  onUse={() => {
                    setEmail(s.email);
                    setPassword(demo.password);
                    signInStaff(s.email, demo.password);
                  }}
                />
              ))}
              <p className="px-1 pt-1 text-xs text-stone-500">Password for every demo account: {demo.password}</p>
            </DemoBox>
          ) : null}
        </form>
      )}

      {error ? <p className="mt-3 rounded-lg bg-red-50 px-3 py-2 text-sm text-red-700">{error}</p> : null}
    </div>
  );
}

function DemoBox({ children }: { children: React.ReactNode }) {
  return (
    <div className="mt-2 rounded-xl border border-dashed border-stone-300 p-2">
      <div className="flex items-center gap-1.5 px-1 pb-1 text-xs font-semibold uppercase tracking-wide text-stone-500">
        <Sparkles size={12} /> Demo accounts
      </div>
      <div className="space-y-1">{children}</div>
    </div>
  );
}

function DemoRow({ label, hint, onUse }: { label: string; hint: string; onUse: () => void }) {
  return (
    <div className="flex items-center gap-3 rounded-lg px-2 py-1.5 hover:bg-stone-50">
      <div className="min-w-0 flex-1">
        <div className="truncate text-sm font-medium text-stone-900">{label}</div>
        <div className="truncate text-xs text-stone-500">{hint}</div>
      </div>
      <button
        type="button"
        onClick={onUse}
        className="shrink-0 rounded-lg bg-teal-700 px-3 py-1.5 text-xs font-semibold text-white hover:bg-teal-800"
      >
        Use demo account
      </button>
    </div>
  );
}
