import { FiArrowRight, FiMail } from "react-icons/fi";
import BinaryBackground from "../components/BinaryBackground";

const contactEmail = import.meta.env?.VITE_CONTACT_EMAIL?.trim();

const field =
  "w-full rounded-lg border border-white/15 bg-[#080f13]/60 px-4 py-3 text-sm text-white placeholder:text-slate-400 focus:border-[#43d9bd] focus:outline-none";

export function ContactContent({ sectionId = "contact", embedded = false }) {
  const Heading = embedded ? "h2" : "h1";
  const headingId = `${sectionId}-heading`;
  const noteId = `${sectionId}-delivery-note`;

  function openEmailDraft(event) {
    event.preventDefault();
    if (!contactEmail) return;

    const form = new FormData(event.currentTarget);
    const replyTo = String(form.get("email")).trim();
    const message = String(form.get("message")).trim();
    const subject = encodeURIComponent("solGuard enquiry");
    const body = encodeURIComponent(`${message}\r\n\r\nReply to: ${replyTo}`);

    window.location.href = `mailto:${contactEmail}?subject=${subject}&body=${body}`;
  }

  return (
    <section
      id={sectionId}
      aria-labelledby={headingId}
      className="mx-auto flex min-h-[65vh] max-w-5xl scroll-mt-24 items-center px-5 py-20 sm:px-8 sm:py-28"
    >
      <div className="w-full rounded-3xl border border-[#43d9bd]/20 bg-[#101c21]/[0.65] px-6 py-10 shadow-lg shadow-[#43d9bd]/5 sm:px-12 sm:py-14">
        <header className="mx-auto mb-8 max-w-xl text-center">
          {/* <span className="mb-5 inline-flex rounded-xl bg-[#43d9bd]/10 p-3 text-xl text-[#43d9bd]">
            <FiMail aria-hidden="true" />
          </span> */}
          <Heading id={headingId} className="text-3xl font-semibold tracking-tight sm:text-4xl">
            Contact the SolGuard team
          </Heading>
          <p className="mt-4 text-sm leading-7 text-slate-300 sm:text-base">
            Ask about a scan, share feedback, or get in touch about our
            smart contract security research.
          </p>
        </header>

        <form onSubmit={openEmailDraft} aria-describedby={noteId} className="mx-auto max-w-xl space-y-5">
          <label className="block">
            <span className="mb-2 block text-sm font-medium">Your email</span>
            <input
              name="email"
              type="email"
              autoComplete="email"
              placeholder="you@example.com"
              required
              className={field}
            />
          </label>

          <label className="block">
            <span className="mb-2 block text-sm font-medium">Message</span>
            <textarea
              name="message"
              rows={4}
              placeholder="How can we help?"
              required
              maxLength={1500}
              className={`${field} resize-y`}
            />
          </label>

          <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
            <p id={noteId} className="text-sm leading-6 text-slate-300">
              {contactEmail
                ? "Opens a draft in your email app."
                : "The contact inbox hasn’t been configured yet."}
            </p>
            <button
              type="submit"
              disabled={!contactEmail}
              className="inline-flex w-fit shrink-0 items-center gap-2 rounded-lg bg-[#43d9bd] px-5 py-3 text-sm font-semibold text-[#062822] transition-colors hover:bg-[#70e6cf] focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-4 focus-visible:outline-[#43d9bd] disabled:cursor-not-allowed disabled:opacity-50"
            >
              Open email draft <FiArrowRight aria-hidden="true" />
            </button>
          </div>
        </form>
      </div>
    </section>
  );
}

export default function Contact() {
  return (
    <div className="relative isolate flex-1 text-white">
      <BinaryBackground color="#43d9bd" spacing={20} radius={200} />
      <div className="relative z-10">
        <ContactContent />
      </div>
    </div>
  );
}
