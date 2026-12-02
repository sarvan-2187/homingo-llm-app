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
};

export type Line = {
  role: "caller" | "agent";
  text: string;
  lang: string | null;
  english: string | null;
  ts: number;
};

export type Receipt = {
  sent: boolean;
  channel?: string | null;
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
  status: "active" | "submitted" | "handoff" | "ended";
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
};

export type BoloEvent =
  | { type: "call_started"; call_id: string; snapshot: Call }
  | { type: "transcript"; call_id: string; index: number; line: Line }
  | { type: "translation"; call_id: string; index: number; english: string }
  | { type: "language"; call_id: string; language: string }
  | { type: "field"; call_id: string; field_id: string; state: Omit<FieldView, "id" | "label" | "type" | "required"> }
  | { type: "submitted"; call_id: string; reference: string }
  | { type: "receipt"; call_id: string } & Receipt
  | { type: "handoff"; call_id: string; reason: string }
  | { type: "ended"; call_id: string; status: Call["status"] }
  | { type: "error"; call_id: string; error: string }
  | { type: "llm"; call_id: string; provider: string; model: string; failed: string | null }
  | { type: "deleted"; call_id: string }
  | { type: "active_form"; call_id: string; form_id: string };

export type Calls = Record<string, Call>;

const LOW_CONFIDENCE = 0.6;

export function applyEvent(calls: Calls, ev: BoloEvent): Calls {
  if (ev.type === "call_started") return { ...calls, [ev.call_id]: ev.snapshot };
  if (ev.type === "deleted") {
    const rest = { ...calls };
    delete rest[ev.call_id];
    return rest;
  }
  if (ev.type === "active_form") return calls;
  const c = calls[ev.call_id];
  if (!c) return calls; // unknown call: caller should fetch its snapshot
  const next: Call = { ...c };
  switch (ev.type) {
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
      break;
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
        sent: ev.sent, channel: ev.channel, to: ev.to, body: ev.body, reason: ev.reason, attempts: ev.attempts,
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
    case "llm":
      next.llm = { provider: ev.provider, model: ev.model, failed: ev.failed };
      break;
  }
  return { ...calls, [ev.call_id]: next };
}

export async function api<T>(path: string, init?: RequestInit): Promise<T> {
  const r = await fetch(API_URL + path, {
    ...init,
    headers: { "Content-Type": "application/json", ...(init?.headers ?? {}) },
  });
  if (!r.ok) throw new Error(`${r.status} ${await r.text()}`);
  return r.json() as Promise<T>;
}

/** POST and read a streamed text reply (used by the "type as caller" box). */
export async function streamText(path: string, body: unknown, onChunk: (s: string) => void) {
  const r = await fetch(API_URL + path, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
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

export const langName = (code: string | null) =>
  code ? (LANG_NAMES[code.split("-")[0]] ?? code) : "Detecting…";
