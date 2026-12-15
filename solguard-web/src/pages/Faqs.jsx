import { useId, useState } from "react";
import { Link } from "react-router-dom";
import { FiArrowRight, FiChevronDown, FiHelpCircle, FiSearch } from "react-icons/fi";
import BinaryBackground from "../components/BinaryBackground";

const faqs = [
  {
    id: "solidity",
    topic: "Live Scan",
    question: "What can I scan with solGuard?",
    answer:
      "Live Scan analyzes Solidity smart contract source code for potential security issues. Start with a sample contract or open a contract you want to review.",
  },
  {
    id: "findings",
    topic: "Analysis",
    question: "How should I use the scan findings?",
    answer:
      "Review each finding alongside the relevant source code. Use it to decide what needs investigation, then test any changes before deploying the contract.",
  },
  {
    id: "reports",
    topic: "Reporting",
    question: "Can I share my scan results?",
    answer:
      "Yes. Export the results as a PDF scan report to share with your team or keep for a follow-up review.",
  },
  {
    id: "audit",
    topic: "Analysis",
    question: "Does a scan replace a smart contract audit?",
    answer:
      "Use scan results as one input to a security review. An audit also considers contract behavior, protocol assumptions, and how the contract interacts with other systems.",
  },
  {
    id: "patches",
    topic: "Roadmap",
    question: "Can solGuard suggest patches and verify them?",
    answer:
      "Patch assistance and verification are planned. The intended workflow is to review a proposed change and then run follow-up checks on the revised contract.",
  },
  {
    id: "vscode",
    topic: "Roadmap",
    question: "Will there be a VS Code extension?",
    answer:
      "Yes, a VS Code extension is planned so you can review findings alongside your Solidity code in the editor.",
  },
];

const panel = "rounded-2xl border border-white/10 bg-[#101c21]/[0.55]";
const focus = "focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-4 focus-visible:outline-[#43d9bd]";

function FaqItem({ faq, open, onToggle, Heading = "h2" }) {
  const id = useId();
  const questionId = `${id}-question`;
  const answerId = `${id}-answer`;

  return (
    <article className={panel}>
      <Heading>
        <button
          id={questionId}
          type="button"
          aria-expanded={open}
          aria-controls={answerId}
          onClick={onToggle}
          className={`flex w-full items-center gap-4 rounded-2xl px-5 py-5 text-left transition-colors hover:bg-white/5 sm:px-6 ${focus}`}
        >
          <span className="rounded-lg bg-[#43d9bd]/10 p-2.5 text-[#43d9bd]">
            <FiHelpCircle aria-hidden="true" />
          </span>
          <span className="min-w-0 flex-1">
            <span className="block text-xs font-medium text-[#43d9bd]">{faq.topic}</span>
            <span className="mt-1 block text-base font-semibold text-white">
              {faq.question}
            </span>
          </span>
          <FiChevronDown
            aria-hidden="true"
            className={`shrink-0 text-lg text-[#43d9bd] transition-transform duration-300 motion-reduce:transition-none ${open ? "rotate-180" : ""}`}
          />
        </button>
      </Heading>
      <div
        id={answerId}
        aria-hidden={!open}
        className={`grid transition-[grid-template-rows,opacity] duration-300 ease-out motion-reduce:transition-none ${open ? "grid-rows-[1fr] opacity-100" : "grid-rows-[0fr] opacity-0"}`}
      >
        <div className="min-h-0 overflow-hidden">
          <p className="mx-5 border-t border-white/10 py-5 text-sm leading-7 text-slate-300 sm:mx-6">
            {faq.answer}
          </p>
        </div>
      </div>
    </article>
  );
}

export function FaqsContent({ sectionId = "faqs", embedded = false }) {
  const [search, setSearch] = useState("");
  const [openId, setOpenId] = useState(null);
  const PageHeading = embedded ? "h2" : "h1";
  const QuestionHeading = embedded ? "h3" : "h2";
  const CalloutHeading = embedded ? "h3" : "h2";
  const query = search.trim().toLowerCase();
  const visibleFaqs = faqs.filter(({ question, answer, topic }) =>
    `${question} ${answer} ${topic}`.toLowerCase().includes(query)
  );

  return (
    <section
      id={sectionId}
      aria-labelledby="faq-heading"
      className="mx-auto max-w-4xl scroll-mt-24 px-5 py-20 sm:px-8 sm:py-28"
    >
        <header className="mb-12 text-center">
          <PageHeading id="faq-heading" className="text-4xl font-semibold tracking-tight sm:text-5xl">
            Frequently Asked Questions
          </PageHeading>
          <p className="mx-auto mt-4 max-w-xl text-sm leading-7 text-slate-300 sm:text-base">
            Find answers about Solidity scans, PDF reports, and what’s planned for solGuard.
          </p>
        </header>

        <label className={`mb-7 flex items-center gap-3 px-5 focus-within:border-[#43d9bd] ${panel}`}>
          <FiSearch aria-hidden="true" className="shrink-0 text-[#43d9bd]" />
          <span className="sr-only">Search FAQs</span>
          <input
            type="search"
            value={search}
            onChange={(event) => setSearch(event.target.value)}
            placeholder="Search FAQs"
            className="w-full bg-transparent py-4 text-sm text-white outline-none placeholder:text-slate-400"
          />
        </label>

        <div className="space-y-4">
          {visibleFaqs.map((faq) => (
            <FaqItem
              key={faq.id}
              faq={faq}
              Heading={QuestionHeading}
              open={openId === faq.id}
              onToggle={() => setOpenId((current) => current === faq.id ? null : faq.id)}
            />
          ))}
          {visibleFaqs.length === 0 && (
            <p role="status" className="py-6 text-center text-sm text-slate-300">
              No questions match your search.
            </p>
          )}
        </div>

        <div className={`mt-12 flex flex-col gap-5 p-6 sm:flex-row sm:items-center sm:justify-between sm:p-8 ${panel}`}>
          <div>
            <CalloutHeading className="text-xl font-semibold">
              Still have a question?
            </CalloutHeading>
            <p className="mt-2 text-sm leading-6 text-slate-300">
              Get in touch with the solGuard team.
            </p>
          </div>
          <Link
            to={embedded ? "#contact" : "/contact"}
            className={`inline-flex w-fit shrink-0 items-center gap-2 rounded-lg bg-[#43d9bd] px-5 py-3 text-sm font-semibold text-[#062822] transition-colors hover:bg-[#70e6cf] ${focus}`}
          >
            Contact us <FiArrowRight aria-hidden="true" />
          </Link>
        </div>
    </section>
  );
}

export default function Faqs() {
  return (
    <div className="relative isolate flex-1 text-white">
      <BinaryBackground color="#43d9bd" spacing={20} radius={200} />
      <div className="relative z-10">
        <FaqsContent />
      </div>
    </div>
  );
}
