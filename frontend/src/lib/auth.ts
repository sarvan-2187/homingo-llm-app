"use client";

import { useSyncExternalStore } from "react";
import { API_URL, tokenHeader } from "./bolo";

export type Session = {
  token: string;
  kind: "staff" | "superadmin" | "applicant";
  org_id?: string | null;
  org_name?: string | null;
  email?: string | null;
  phone?: string | null;
};

const KEY = "bolo.session";
const listeners = new Set<() => void>();
let cached: { raw: string | null; value: Session | null } = { raw: null, value: null };

export function getSession(): Session | null {
  if (typeof window === "undefined") return null;
  const raw = window.localStorage.getItem(KEY);
  if (raw !== cached.raw) {
    let value: Session | null = null;
    try {
      value = raw ? (JSON.parse(raw) as Session) : null;
    } catch {
      value = null;
    }
    cached = { raw, value };
  }
  return cached.value;
}

export function setSession(s: Session | null) {
  if (s) window.localStorage.setItem(KEY, JSON.stringify(s));
  else window.localStorage.removeItem(KEY);
  listeners.forEach((l) => l());
}

export const clearSession = () => setSession(null);

function subscribe(cb: () => void) {
  listeners.add(cb);
  const onStorage = (e: StorageEvent) => e.key === KEY && cb();
  window.addEventListener("storage", onStorage);
  return () => {
    listeners.delete(cb);
    window.removeEventListener("storage", onStorage);
  };
}

/** The signed-in session; `undefined` while rendering on the server (not known yet). */
export function useSession(): Session | null | undefined {
  return useSyncExternalStore(subscribe, getSession, () => undefined);
}

export const isStaff = (s: Session | null | undefined) => s?.kind === "staff" || s?.kind === "superadmin";

export const authHeader = tokenHeader;

async function post<T>(path: string, body: unknown): Promise<T> {
  const r = await fetch(API_URL + path, {
    method: "POST",
    headers: { "Content-Type": "application/json", ...authHeader() },
    body: JSON.stringify(body),
  });
  if (!r.ok) {
    let msg = `Error ${r.status}`;
    try {
      msg = (await r.json()).detail ?? msg;
    } catch {}
    throw new Error(msg);
  }
  return r.json() as Promise<T>;
}

export async function staffLogin(email: string, password: string): Promise<Session> {
  const r = await post<{ token: string; role: Session["kind"]; org_id: string; org_name: string; email: string }>(
    "/api/auth/staff/login",
    { email, password },
  );
  const s: Session = { token: r.token, kind: r.role, org_id: r.org_id, org_name: r.org_name, email: r.email };
  setSession(s);
  return s;
}

export const sendCode = (phone: string) => post<{ sent: boolean; demo: boolean }>("/api/auth/applicant/code", { phone });

export async function applicantLogin(phone: string, code: string): Promise<Session> {
  const r = await post<{ token: string; phone: string }>("/api/auth/applicant/login", { phone, code });
  const s: Session = { token: r.token, kind: "applicant", phone: r.phone };
  setSession(s);
  return s;
}

export async function logout() {
  try {
    await post("/api/auth/logout", {});
  } catch {}
  clearSession();
}

export type DemoAccounts = {
  staff: { email: string; org_id: string; org_name: string; role: string }[];
  password: string;
  applicants: string[];
  code: string;
};
