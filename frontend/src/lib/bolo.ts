// Types and state reducer for Bolo call events coming from the backend WebSocket.

export const API_URL = process.env.NEXT_PUBLIC_BOLO_API_URL ?? "http://localhost:8000";
export const WS_URL = API_URL.replace(/^http/, "ws") + "/ws";

export type FieldView = {
  id: string;
  label: string;
  type: string;
  required: boolean;
  value: string | null;
  raw: string | null;
  confidence: number;
  confirmed: boolean;
  visible?: boolean; // false = question does not apply (branching)
};

export type Line = {
  role: "caller" | "agent" | "officer";
  text: string;
  lang: string | null;
  english: string | null;
  ts: number;
};

export type Receipt = {
  sent: boolean;
  channel?: string | null;
  channels?: string[];
  to?: string;
  body?: string;
  reason?: string;
  attempts?: { channel: string; ok: boolean; error?: string }[];
};

export type Call = {
  id: string;
  form_id: string;
  form_title: string;
  caller: string | null;
  channel: string;
  language: string | null;
  language_locked?: boolean; // fixed on the dashboard: the call never changes language
  heard_language?: string | null; // speech recognition's latest guess (shown, never switches the call)
  duplicates?: Duplicate[]; // other applications on this form with the same phone or Aadhaar last 4
  delivery?: { ok: boolean; status: number | null; error: string | null; attempts: number; host: string } | null;
  status: "active" | "submitted" | "handoff" | "ended" | "resumed" | "declined" | "deleted";
  org_id?: string;
  org_status?: OrgStatus | null;
  org_status_reason?: string | null;
  status_history?: { status: OrgStatus; reason: string | null; at: number; by: string | null }[];
  consent_at?: number | null;
  awaiting_consent?: boolean; // the caller has not agreed yet: no number or transcript is shown or stored
  deleted_at?: number;
  reference: string | null;
  handoff_reason: string | null;
  started_at: number;
  ended_at: number | null;
  fields: FieldView[];
  flagged: string[];
  transcript: Line[];
  receipt?: Receipt | null;
  error?: string;
  llm?: { provider: string; model: string; failed: string | null };
  doc_link?: DocLink | null;
  doc_check?: DocCheck | null;
  doc_uploaded?: boolean;
  resumed_from?: string | null;
  draft?: Draft | null;
  pace?: "normal" | "simple";
  alerts?: string[];
  web_checks?: Record<string, { status: string; title?: string; url?: string }> | null;
  org_sources?: string[];
  typed?: Record<string, string>;
  lookups?: Record<string, Lookup>;
};

export type Lookup = { status: "found" | "none" | "error"; spoken: string; official?: string; domain?: string };

export type Draft = {
  title: string;
  organisation: string;
  category: string;
  brand_color: string;
  fields: { id: string; label: string; type: string; options?: string[]; help?: string }[];
  published_form_id: string | null;
};

export type DocLink = { url: string; doc_type: string; expires_at: number };
export type DocCheck = {
  doc_type: string;
  result: Record<string, "match" | "mismatch" | "unreadable">;
  extracted: { name: string | null; dob: string | null; number_last4: string | null };
};

export type OrgStatus = "received" | "under_review" | "approved" | "needs_document" | "rejected";

export const ORG_STATUSES: { id: OrgStatus; label: string }[] = [
  { id: "received", label: "Received" },
  { id: "under_review", label: "Under review" },
  { id: "approved", label: "Approved" },
  { id: "needs_document", label: "Needs a document" },
  { id: "rejected", label: "Rejected" },
];

export type Duplicate = {
  call_id: string;
  reference: string | null;
  match: string; // "phone", "aadhaar_last4" or "phone+aadhaar_last4"
  value: string;
  at: number;
};

export const duplicateReason = (d: Duplicate) =>
  d.match
    .split("+")
    .map((m) => (m === "phone" ? `same phone ${d.value.split(", ")[0]}` : `same Aadhaar last 4 (${d.value.split(", ").pop()})`))
    .join(" and ");

export type BoloEvent =
  | { type: "call_started"; call_id: string; snapshot: Call }
  | { type: "transcript"; call_id: string; index: number; line: Line }
  | { type: "translation"; call_id: string; index: number; english: string }
  | { type: "language"; call_id: string; language: string; locked?: boolean }
  | { type: "heard_language"; call_id: string; language: string }
  | { type: "duplicates"; call_id: string; duplicates: Duplicate[] }
  | ({ type: "delivery"; call_id: string } & NonNullable<Call["delivery"]>)
  | { type: "field"; call_id: string; field_id: string; state: Omit<FieldView, "id" | "label" | "type" | "required"> }
  | { type: "submitted"; call_id: string; reference: string }
  | { type: "receipt"; call_id: string } & Receipt
  | { type: "handoff"; call_id: string; reason: string }
  | { type: "ended"; call_id: string; status: Call["status"] }
  | { type: "error"; call_id: string; error: string }
  | { type: "llm"; call_id: string; provider: string; model: string; failed: string | null }
  | { type: "deleted"; call_id: string }
  | ({ type: "doc_link"; call_id: string } & DocLink)
  | { type: "doc_uploaded"; call_id: string; doc_type: string }
  | { type: "resumed"; call_id: string; from_call: string; fields: string[] }
  | { type: "form_draft"; call_id: string; draft: Draft }
  | { type: "form_built"; call_id: string; form_id: string; title: string }
  | ({ type: "doc_check"; call_id: string } & DocCheck)
  | { type: "public_url"; call_id: string; url: string }
  | { type: "missed_call"; call_id: string; number: string; scheduled?: boolean; reason?: string }
  | { type: "pace"; call_id: string; pace: "normal" | "simple" }
  | { type: "alert"; call_id: string; kind: string; sent: boolean }
  | { type: "web_checks"; call_id: string; checks: Record<string, { status: string; title?: string; url?: string }> }
  | { type: "org_info"; call_id: string; question: string; sources: string[] }
  | { type: "knowledge"; call_id: string; form_id: string }
  | { type: "opening_alerts"; call_id: string; form_id: string; new: number; alerts: number }
  | { type: "active_form"; call_id: string; form_id: string }
  | { type: "typed"; call_id: string; field_id: string | null; status: string; detail?: string | null }
  | ({ type: "lookup"; call_id: string; field_id: string } & Lookup)
  | { type: "status"; call_id: string; status: OrgStatus; reason: string | null; history: Call["status_history"] }
  | { type: "consent"; call_id: string; agreed: boolean; caller?: string | null }
  | { type: "forms_changed"; call_id: string; form_id: string };

export type Calls = Record<string, Call>;

const LOW_CONFIDENCE = 0.6;

export function applyEvent(calls: Calls, ev: BoloEvent): Calls {
  if (ev.type === "call_started") return { ...calls, [ev.call_id]: ev.snapshot };
  if (ev.type === "deleted") {
    const rest = { ...calls };
    delete rest[ev.call_id];
    return rest;
  }
  if (["active_form", "public_url", "missed_call", "knowledge", "opening_alerts", "forms_changed"].includes(ev.type))
    return calls;
  const c = calls[ev.call_id];
  if (!c) return calls; // unknown call: caller should fetch its snapshot
  const next: Call = { ...c };
  switch (ev.type) {
    case "status":
      next.org_status = ev.status;
      next.org_status_reason = ev.reason;
      next.status_history = ev.history ?? next.status_history;
      break;
    case "consent":
      if (ev.agreed) {
        next.consent_at = Date.now() / 1000;
        next.awaiting_consent = false;
        next.caller = ev.caller ?? next.caller;
      } else {
        next.status = "declined";
        next.transcript = [];
      }
      break;
    case "transcript": {
      const t = [...c.transcript];
      t[ev.index] = ev.line;
      next.transcript = t;
      break;
    }
    case "translation": {
      const t = [...c.transcript];
      if (t[ev.index]) t[ev.index] = { ...t[ev.index], english: ev.english };
      next.transcript = t;
      break;
    }
    case "language":
      next.language = ev.language;
      if (ev.locked) next.language_locked = true;
      break;
    case "heard_language":
      next.heard_language = ev.language;
      break;
    case "duplicates":
      next.duplicates = ev.duplicates;
      break;
    case "delivery": {
      const { ok, status, error, attempts, host } = ev;
      next.delivery = { ok, status, error, attempts, host };
      break;
    }
    case "field": {
      next.fields = c.fields.map((f) => (f.id === ev.field_id ? { ...f, ...ev.state } : f));
      next.flagged = next.fields
        .filter((f) => f.value !== null && f.confidence < LOW_CONFIDENCE)
        .map((f) => f.id);
      break;
    }
    case "submitted":
      next.status = "submitted";
      next.reference = ev.reference;
      break;
    case "receipt":
      next.receipt = {
        sent: ev.sent, channel: ev.channel, channels: ev.channels, to: ev.to, body: ev.body, reason: ev.reason,
        attempts: ev.attempts,
      };
      break;
    case "handoff":
      next.status = "handoff";
      next.handoff_reason = ev.reason;
      break;
    case "ended":
      next.status = ev.status;
      next.ended_at = Date.now() / 1000;
      break;
    case "error":
      next.error = ev.error;
      break;
    case "doc_link":
      next.doc_link = { url: ev.url, doc_type: ev.doc_type, expires_at: ev.expires_at };
      next.doc_check = null;
      next.doc_uploaded = false;
      break;
    case "web_checks":
      next.web_checks = ev.checks;
      break;
    case "org_info":
      next.org_sources = [...(c.org_sources ?? []), ...ev.sources];
      break;
    case "alert":
      next.alerts = [...(c.alerts ?? []), ev.kind];
      break;
    case "pace":
      next.pace = ev.pace;
      break;
    case "form_draft":
      next.draft = ev.draft;
      break;
    case "form_built":
      next.draft = next.draft ? { ...next.draft, published_form_id: ev.form_id } : next.draft;
      next.status = "submitted";
      break;
    case "resumed":
      next.resumed_from = ev.from_call;
      break;
    case "doc_uploaded":
      next.doc_uploaded = true;
      break;
    case "doc_check":
      next.doc_check = { doc_type: ev.doc_type, result: ev.result, extracted: ev.extracted };
      break;
    case "llm":
      next.llm = { provider: ev.provider, model: ev.model, failed: ev.failed };
      break;
    case "typed":
      if (ev.field_id) next.typed = { ...(c.typed ?? {}), [ev.field_id]: ev.status };
      break;
    case "lookup":
      next.lookups = {
        ...(c.lookups ?? {}),
        [ev.field_id]: { status: ev.status, spoken: ev.spoken, official: ev.official, domain: ev.domain },
      };
      break;
  }
  return { ...calls, [ev.call_id]: next };
}

/** Bearer header for the signed-in user (staff or applicant), read from localStorage. */
export function tokenHeader(): Record<string, string> {
  if (typeof window === "undefined") return {};
  try {
    const s = JSON.parse(window.localStorage.getItem("bolo.session") ?? "null");
    return s?.token ? { Authorization: `Bearer ${s.token}` } : {};
  } catch {
    return {};
  }
}

/** WebSocket URL with the sign-in token (the backend filters events to the staff member's organisation). */
export function wsUrl(path = "/ws"): string {
  const h = tokenHeader().Authorization;
  const base = API_URL.replace(/^http/, "ws") + path;
  return h ? `${base}?token=${encodeURIComponent(h.slice(7))}` : base;
}

export class ApiError extends Error {
  constructor(public status: number, message: string) {
    super(message);
  }
}

export async function api<T>(path: string, init?: RequestInit): Promise<T> {
  const r = await fetch(API_URL + path, {
    ...init,
    headers: { "Content-Type": "application/json", ...tokenHeader(), ...(init?.headers ?? {}) },
  });
  if (!r.ok) throw new ApiError(r.status, `${r.status} ${await r.text()}`);
  return r.json() as Promise<T>;
}

/** Multipart upload (photos, PDFs) with the sign-in token. api() always sends JSON, so files go through here. */
export async function upload<T>(path: string, form: FormData): Promise<T> {
  const r = await fetch(API_URL + path, { method: "POST", body: form, headers: tokenHeader() });
  if (!r.ok) {
    const text = await r.text();
    let detail = text;
    try {
      const d = JSON.parse(text).detail;
      if (typeof d === "string") detail = d;
    } catch {
      /* not JSON */
    }
    throw new ApiError(r.status, detail);
  }
  return r.json() as Promise<T>;
}

/** The readable reason from an api() error ("422 {\"detail\": ...}"), or the message itself. */
export function errorText(e: unknown): string {
  if (!(e instanceof Error)) return "Something went wrong.";
  const body = e.message.replace(/^\d+ /, "");
  try {
    const d = JSON.parse(body).detail;
    return typeof d === "string" ? d : body;
  } catch {
    return body;
  }
}

export type OcrStatus = { configured: boolean; online: boolean; gpu?: string | null; languages?: string[]; reason?: string };

/** Open a staff-only file (PDF) in a new tab: fetched with the sign-in token, shown from a blob URL. */
export async function openAuthed(path: string) {
  const win = window.open("", "_blank");
  const r = await fetch(API_URL + path, { headers: tokenHeader() });
  if (!r.ok) {
    win?.close();
    return;
  }
  const url = URL.createObjectURL(await r.blob());
  if (win) win.location.href = url;
  else window.open(url, "_blank");
}

/** POST and read a streamed text reply (used by the "type as caller" box). */
export async function streamText(path: string, body: unknown, onChunk: (s: string) => void) {
  const r = await fetch(API_URL + path, {
    method: "POST",
    headers: { "Content-Type": "application/json", ...tokenHeader() },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  if (!r.ok || !r.body) throw new Error(`${r.status}`);
  const reader = r.body.getReader();
  const dec = new TextDecoder();
  for (;;) {
    const { done, value } = await reader.read();
    if (done) break;
    onChunk(dec.decode(value, { stream: true }));
  }
}

export const LANG_NAMES: Record<string, string> = {
  hi: "Hindi", ta: "Tamil", te: "Telugu", kn: "Kannada", ml: "Malayalam", bn: "Bengali",
  mr: "Marathi", gu: "Gujarati", pa: "Punjabi", or: "Odia", ur: "Urdu", en: "English",
};

const MIXED: Record<string, string> = { "hi-Latn": "Hinglish", "ta-Latn": "Tanglish", "te-Latn": "Tenglish", "kn-Latn": "Kanglish" };

export const langName = (code: string | null) =>
  code ? (MIXED[code] ?? LANG_NAMES[code.split("-")[0]] ?? code) : "Detecting…";
