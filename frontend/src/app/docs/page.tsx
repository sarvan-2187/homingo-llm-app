import type { Metadata } from "next";
import type { ReactNode } from "react";
import { Footer, Nav } from "@/components/Site";

export const metadata: Metadata = { title: "Docs · Bolo" };

const SECTIONS = [
  ["quick-start", "Quick start"],
  ["how-it-works", "How it works"],
  ["two-audiences", "Organisations and applicants"],
  ["demo-accounts", "Demo accounts"],
  ["live-form-fill", "Live form fill"],
  ["phone-calls", "Phone calls"],
  ["languages", "Languages"],
  ["olostep", "Olostep"],
  ["crustdata", "Crustdata"],
  ["receipts", "SMS and WhatsApp"],
  ["staff", "Dashboard and staff tools"],
  ["configuration", "Configuration"],
  ["api", "API"],
  ["privacy", "Privacy and safety"],
  ["troubleshooting", "Troubleshooting"],
] as const;

function Section({ id, title, children }: { id: string; title: string; children: ReactNode }) {
  return (
    <section id={id} className="scroll-mt-24 border-b border-stone-100 py-10">
      <h2 className="text-2xl font-semibold tracking-tight text-stone-900">{title}</h2>
      <div className="mt-4 space-y-4 leading-7 text-stone-700">{children}</div>
    </section>
  );
}

function Code({ children }: { children: string }) {
  return (
    <pre className="overflow-x-auto rounded-xl bg-stone-950 p-4 text-sm leading-6 text-stone-100">
      <code>{children}</code>
    </pre>
  );
}

function C({ children }: { children: ReactNode }) {
  return <code className="rounded bg-stone-100 px-1.5 py-0.5 text-[0.9em] text-stone-800">{children}</code>;
}

const ENV: [string, string][] = [
  ["LLM_PROVIDERS", "Order of AI providers to try, e.g. gemini,groq. Failed ones cool down and the next takes over."],
  ["GEMINI_API_KEY · GROQ_API_KEY · OPENROUTER_API_KEY", "At least one AI key. Several keys per provider, comma separated."],
  ["OLOSTEP_API_KEY", "Website reading (paste a link, knowledge, openings, online checks). Several keys, comma separated."],
  ["CRUSTDATA_API_KEY", "Official college and company names. Several keys, comma separated."],
  ["SMS_PROVIDERS", "Receipt channels in order: android, whatsapp, twilio, log."],
  ["RECEIPT_MODE", "first (stop at the first channel that works) or all (SMS and WhatsApp)."],
  ["RECEIPT_PDF", "1 (default) sends the filled form as a PDF on WhatsApp; 0 turns it off."],
  ["ANDROID_SMS_URL · _USER · _PASS", "SMS Gateway for Android in local-server mode: real SMS from your own SIM."],
  ["WHATSAPP_TOKEN · WHATSAPP_PHONE_NUMBER_ID", "WhatsApp Cloud API (a free Meta test number works)."],
  ["BOLO_PUBLIC_URL", "Address phones use to open ID-photo links (your laptop's LAN IP or a tunnel)."],
  ["BOLO_LAN_DASHBOARD · BOLO_CORS", "Open the dashboard and backstage to other devices on a private network."],
  ["BOLO_WATCH_MINUTES", "Background openings check (off unless set, minimum 30)."],
];

const API: [string, string][] = [
  ["GET /api/health", "Is the backend up, how many live calls"],
  ["GET /api/forms · GET /api/forms/{id}", "Forms and their questions"],
  ["POST /api/forms/from-url", "Import a Tally / Google form (live typing) or build one from any page (Olostep)"],
  ["PUT /api/forms/{id}/target", "Allow or stop Submit on an imported real form"],
  ["POST /api/forms/{id}/learn · GET …/knowledge", "Read the organisation's website for caller questions"],
  ["PUT /api/forms/{id}/watch · POST …/watch/check", "Openings watch"],
  ["GET · PUT /api/active-form · /api/active-language", "What the phone line asks, and in which language"],
  ["POST /api/calls · /greet · /turn · /end", "Run a call: the voice bot (BOLO_SERVICE_TOKEN) or staff on their own forms"],
  ["POST /api/calls/{id}/officer", "Staff: re-check an answer or pass a message"],
  ["POST /api/calls/{id}/typed", "The filler reports what it typed into the real form"],
  ["GET /api/calls/{id}/pdf", "Filled form as PDF"],
  ["GET /api/olostep · GET /api/crustdata · GET /api/llm", "Partner and AI status (counts only, never keys)"],
  ["WS /ws · /ws/calls/{id}", "Live events: transcript, fields, lookups, typing, receipts"],
];

export default function Docs() {
  return (
    <main className="flex min-h-screen flex-col bg-white">
      <div className="border-b border-stone-200">
        <Nav light={false} />
      </div>
      <div className="mx-auto flex w-full max-w-6xl gap-10 px-6">
        <aside className="sticky top-0 hidden h-screen w-56 shrink-0 overflow-y-auto py-10 md:block">
          <div className="mb-3 text-xs font-semibold uppercase tracking-wide text-stone-400">Documentation</div>
          <nav className="flex flex-col gap-1.5 text-sm">
            {SECTIONS.map(([id, label]) => (
              <a key={id} href={`#${id}`} className="text-stone-600 hover:text-orange-600">
                {label}
              </a>
            ))}
          </nav>
        </aside>

        <article className="min-w-0 flex-1 py-6">
          <h1 className="pt-6 text-4xl font-semibold tracking-tight text-stone-900">Bolo documentation</h1>
          <p className="mt-3 text-lg text-stone-600">
            Bolo turns any application form into a phone call. Callers speak in their own language; Bolo asks the
            questions, reads every answer back, and fills the form, including real Tally and Google forms, live.
          </p>

          <Section id="quick-start" title="Quick start">
            <p>Three programs, each in its own terminal. The tests run offline with fake AI providers.</p>
            <Code>{`# 1. Backend
cd backend && cp .env.example .env      # add at least one AI key (GEMINI_API_KEY is free)
uv run uvicorn bolo.api:app --host 0.0.0.0 --port 8000

# 2. Dashboard and landing page
cd frontend && npm install && npm run dev  # http://localhost:3000, dashboard at /dashboard

# 3. Voice (Mac: browser call)
cd voice && cp .env.example .env          # STT_ENGINE=mlx
uv run --extra mac bot.py                 # http://localhost:7860/client/

# 4. Live typing into real forms (laptop that shows the form)
cd filler && uv sync && uv run python -m filler`}</Code>
            <p>
              No microphone handy? On the dashboard, press <C>+ Test call</C> and type as the caller.
            </p>
          </Section>

          <Section id="how-it-works" title="How it works">
            <p>
              A call reaches <b>Asterisk</b> (phone line or a free softphone app) or the browser. <b>Pipecat</b> runs the
              audio: <b>Whisper</b> turns speech into text in any of the supported languages and <b>Piper</b> speaks the
              replies in a male voice. The <b>Bolo agent</b> holds the form: it asks one question at a time, saves the
              answer with a tool call, reads it back (numbers, dates and emails are spelled by code), and only moves on
              when the caller says yes.
            </p>
            <p>
              The AI behind the agent is a <b>router</b>: Gemini, Groq, OpenRouter or Claude in your chosen order. If one
              runs out or is rate limited, the next takes over mid-call. Every event (words, answers, checks, typing)
              streams to the dashboard and the backstage page over WebSockets.
            </p>
          </Section>

          <Section id="two-audiences" title="Organisations and applicants">
            <p>
              <b>Organisations</b> (staff) sign in with email and password and see only their own forms, calls and
              applicants. They open or close each form on the shared line and the public Apply page, and set each
              submitted application&apos;s status: received, under review, approved, needs a document (with a reason) or
              rejected. The applicant gets an SMS in their language. The Bolo <b>super-admin</b> runs the shared number:
              one form, the voice form builder, or the <b>menu</b>, where callers pick any open form by name or keypad.
            </p>
            <p className="mt-3">
              <b>Applicants</b> need nothing but a phone. On any call they can ask &quot;mera application ka status?&quot;
              (matched by caller ID, or by the reference from their SMS) or &quot;mera data hata do&quot; (an SMS code they
              read back confirms it). Smartphone users can also sign in at <C>/me</C> with their number and a one-time
              code to see applications, PDFs and receipts, or delete their data.
            </p>
            <p className="mt-3">
              Safety: before the first question Bolo says who receives the answers and asks for consent; a no keeps only a
              &quot;caller declined&quot; note. Every SMS ends with &quot;Bolo never asks for money or OTPs&quot;. Deleting
              reaches every organisation; each keeps only &quot;deleted at the applicant&apos;s request&quot;.
            </p>
          </Section>

          <Section id="demo-accounts" title="Demo accounts">
            <p>Shown on the sign-in page with a &quot;Use demo account&quot; button. They work only for these demo accounts.</p>
            <ul className="mt-3 list-disc space-y-1 pl-5">
              <li>Staff: <C>admin@swiftdrop.demo</C>, <C>admin@nesteasy.demo</C>, <C>admin@skillup.demo</C>. Password <C>bolo-demo</C>. There is no demo super-admin: it is set with <C>BOLO_SUPERADMIN_EMAIL</C> and <C>BOLO_SUPERADMIN_PASSWORD</C>.</li>
              <li>Applicants: <C>9000000001</C> and <C>9000000002</C>, code <C>123456</C>. No real SMS is ever sent to them; each has sample applications.</li>
              <li>Real numbers get a real code by SMS, so an SMS channel must be set up (see SMS and WhatsApp).</li>
            </ul>
          </Section>

          <Section id="live-form-fill" title="Live form fill">
            <ol className="list-decimal space-y-2 pl-5">
              <li>
                On the dashboard, paste a <b>Tally</b> or <b>Google Forms</b> link and press Create. Bolo reads every
                question, option, page and show-if rule from the page itself and makes it the live phone line.
              </li>
              <li>
                Start the filler on the laptop that faces the audience: <C>cd filler && uv run python -m filler</C>.
                When a call starts on that form, Chrome opens it full screen with a caption bar.
              </li>
              <li>
                Each answer is typed into the real form the moment the caller confirms it. Corrections are retyped;
                answers the caller takes back are cleared; Next and Back are pressed for multi-page forms.
              </li>
              <li>
                Submit is <b>off</b> for every imported form. Tick &quot;Let Bolo press Submit&quot; only on forms you
                own.
              </li>
            </ol>
            <p>
              Open <C>/backstage</C> on a second screen to show each answer moving through Heard, Understood, Checked,
              Read back and Typed into form. Questions where the applicant ticks several options are listed as
              &quot;left for the applicant&quot;; forms behind a login or CAPTCHA are not supported.
            </p>
          </Section>

          <Section id="phone-calls" title="Phone calls">
            <p>
              <b>Free, no SIM:</b> install Linphone or Zoiper on a phone on the same Wi-Fi, add a SIP account (user{" "}
              <C>6001</C>, the password in <C>voice/asterisk/config/pjsip.conf</C>, domain = the Asterisk machine&apos;s
              IP) and dial <C>9595</C>.
            </p>
            <p>
              <b>Real number:</b> add a SIP trunk (for example Exotel) in <C>pjsip.conf</C>. <b>Missed call:</b> extension
              200 schedules a free callback. <b>Backup:</b> the browser call at <C>:7860/client/</C>.
            </p>
          </Section>

          <Section id="languages" title="Languages">
            <p>
              Hindi, Tamil, Telugu, Kannada, Malayalam and English, plus mixed speech such as Hinglish and Tanglish. Set
              the line&apos;s language on the dashboard, or let callers choose with the keypad (1, 2, 3...). Receipts go
              out in the caller&apos;s language; Hinglish and Tanglish callers get English letters, which every feature
              phone can show.
            </p>
          </Section>

          <Section id="olostep" title="Olostep (website reading)">
            <ul className="list-disc space-y-2 pl-5">
              <li>
                <b>Paste a link:</b> any careers or admission page becomes a phone form.
              </li>
              <li>
                <b>Learn:</b> Bolo reads the organisation&apos;s site before calls, so callers can ask &quot;salary kitna
                milega?&quot; and get the site&apos;s answer, or &quot;I don&apos;t know&quot;.
              </li>
              <li>
                <b>Openings watch:</b> new openings that fit an applicant&apos;s city go out once by SMS/WhatsApp.
              </li>
              <li>
                <b>Checked online:</b> chosen answers (such as an area) are searched after the call.
              </li>
            </ul>
          </Section>

          <Section id="crustdata" title="Crustdata (official names)">
            <p>
              For questions that ask for a college or company name, Bolo looks the name up, reads the official name back,
              and saves it only if the caller agrees. It never guesses: when several organisations match equally well
              (&quot;IIT Madras&quot; returns its fest, foundation and centres), it makes no suggestion. Only the
              organisation name is sent, never personal details.
            </p>
          </Section>

          <Section id="receipts" title="SMS and WhatsApp">
            <p>
              Receipts reach feature phones as SMS in the caller&apos;s language, sent from your own Android phone with
              SMS Gateway for Android (local server mode), or via Twilio. With a WhatsApp Cloud API number, the receipt and
              the filled form as a PDF arrive on WhatsApp. WhatsApp needs the person to have messaged your number in the
              last 24 hours. Without any channel set up, receipts appear on the dashboard so the demo never breaks, but sign-in
              codes for real numbers cannot be sent (use the demo numbers). <b>Free option:</b> install SMS Gateway for
              Android on a spare Android phone with an Indian SIM (most prepaid plans include 100 SMS a day), start its
              local server, and set <C>ANDROID_SMS_URL</C>, <C>ANDROID_SMS_USER</C>, <C>ANDROID_SMS_PASS</C>.
            </p>
          </Section>

          <Section id="staff" title="Dashboard and staff tools">
            <p>
              The dashboard shows live calls, transcripts with English translation, each answer and its confidence,
              receipts and alerts. Staff can ask Bolo to re-check an answer, pass a message to the caller, download the
              filled PDF, switch the phone line&apos;s form and language, and build a new form by talking. Judge mode puts
              one call full screen.
            </p>
          </Section>

          <Section id="configuration" title="Configuration">
            <p>
              Settings live in <C>backend/.env</C> (copy <C>.env.example</C>). Real keys go only in <C>.env</C>.
            </p>
            <div className="overflow-x-auto rounded-xl border border-stone-200">
              <table className="w-full text-sm">
                <tbody>
                  {ENV.map(([k, v]) => (
                    <tr key={k} className="border-b border-stone-100 last:border-0">
                      <td className="whitespace-nowrap p-3 font-mono text-xs text-stone-900">{k}</td>
                      <td className="p-3 text-stone-600">{v}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </Section>

          <Section id="api" title="API">
            <p>
              The backend serves a REST API on port 8000 (interactive reference at <C>/docs</C> on the backend, FastAPI).
            </p>
            <div className="overflow-x-auto rounded-xl border border-stone-200">
              <table className="w-full text-sm">
                <tbody>
                  {API.map(([k, v]) => (
                    <tr key={k} className="border-b border-stone-100 last:border-0">
                      <td className="whitespace-nowrap p-3 font-mono text-xs text-stone-900">{k}</td>
                      <td className="p-3 text-stone-600">{v}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </Section>

          <Section id="privacy" title="Privacy and safety">
            <ul className="list-disc space-y-2 pl-5">
              <li>Speech recognition and voices run on your own machine; caller audio does not leave it.</li>
              <li>Staff endpoints answer only this machine unless you open them for a private network.</li>
              <li>Only organisation names go to Crustdata, and only public organisation pages go to Olostep.</li>
              <li>Unconfirmed answers are never typed into a real form; Submit is off unless you allow it.</li>
              <li>ID photos are read, checked and deleted; links expire.</li>
            </ul>
          </Section>

          <Section id="troubleshooting" title="Troubleshooting">
            <ul className="list-disc space-y-2 pl-5">
              <li>
                <b>Long pauses:</b> free AI tiers hit rate limits. <C>GET /api/llm</C> shows which provider is cooling
                down; add a second key or provider.
              </li>
              <li>
                <b>A box was not typed:</b> backstage shows &quot;not found&quot; and the caption says why (for example
                the form would not go to the next page because a required question is empty).
              </li>
              <li>
                <b>Phone cannot open the ID link:</b> set <C>BOLO_PUBLIC_URL</C> to your laptop&apos;s LAN address and
                start the backend with <C>--host 0.0.0.0</C>.
              </li>
              <li>
                <b>No receipt arrived:</b> without SMS or WhatsApp settings, receipts only show on the dashboard.
              </li>
            </ul>
          </Section>
        </article>
      </div>
      <Footer />
    </main>
  );
}
