import { Link } from "react-router-dom";
import BinaryBackground from "../components/BinaryBackground";
import {
  FiArrowRight,
  FiCheckCircle,
  FiCode,
  FiCrosshair,
  FiFileText,
  FiSearch,
  FiTerminal,
  FiTrendingUp,
  FiTool,
} from "react-icons/fi";

const capabilities = [
  {
    title: "Solidity Analysis",
    icon: FiSearch,
    description: "Scan Solidity source for potential security issues.",
    details: ["Review findings from the scan", "Focus on flagged parts of the contract"],
  },
  {
    title: "Finding Review",
    icon: FiCrosshair,
    description: "Review flagged issues in the context of your contract.",
    details: ["Read the finding alongside the source", "Decide what needs a closer look"],
  },
  {
    title: "Scan Reports",
    icon: FiFileText,
    description: "Export scan results as a PDF for review and handoff.",
    details: ["Keep a record of the scan", "Share findings with your team"],
  },
  {
    title: "Patch Assistance",
    icon: FiTool,
    planned: true,
    description: "Review proposed changes for supported findings.",
    details: ["Compare patch proposals with the original code", "Choose which changes to apply"],
  },
  {
    title: "Verification",
    icon: FiCheckCircle,
    planned: true,
    description: "Check whether a revised contract addresses the original finding.",
    details: ["Run checks on the changed contract", "Compare results before and after the change"],
  },
  {
    title: "VS Code Extension",
    icon: FiCode,
    planned: true,
    description: "Bring SolGuard findings into your editor.",
    details: ["Scan while working on a contract", "Open findings alongside the relevant code"],
  },
];

const researchContributions = [
  {
    title: "Solidity Analysis Pipeline",
    icon: FiSearch,
    description:
      "We built a pipeline that takes Solidity source and produces security findings for review.",
  },
  {
    title: "Source-Level Review",
    icon: FiCrosshair,
    description:
      "We present findings alongside the relevant contract code so developers can inspect each issue in context.",
  },
  {
    title: "Scan Timing and Reporting",
    icon: FiTrendingUp,
    description:
      "We include scan timings and findings in PDF reports so reviewers can see what was flagged and how long the scan took.",
  },
  {
    title: "Patch and Verification Research",
    icon: FiTool,
    description:
      "Our next research step is to propose changes for selected findings and check whether those changes address the original issue.",
  },
];

const workflow = [
  { step: "Analyze", input: "Solidity source", output: "Scan findings" },
  { step: "Review", input: "Findings and source", output: "Issues to investigate and a PDF report" },
  { step: "Patch", input: "Selected finding", output: "Proposed code change", planned: true },
  { step: "Verify", input: "Revised contract", output: "Follow-up check results", planned: true },
];

const panel = "rounded-2xl border border-white/10 bg-[#101c21]/[0.55]";
const primary =
  "inline-flex w-fit items-center gap-2 rounded-lg bg-[#43d9bd] px-5 py-3 text-sm font-semibold text-[#062822] transition-colors hover:bg-[#70e6cf] focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-4 focus-visible:outline-[#43d9bd]";

export default function Services() {
  return (
    <div className="relative isolate flex-1 text-white">
      <BinaryBackground color="#43d9bd" spacing={20} radius={200} />
      <div className="relative z-10">
        <ServicesContent />
      </div>
    </div>
  );
}

export function ServicesContent({ sectionId = "services", embedded = false }) {
  const PageHeading = embedded ? "h2" : "h1";
  const SectionHeading = embedded ? "h3" : "h2";
  const ResearchCardHeading = embedded ? "h4" : "h3";

  return (
    <section
      id={sectionId}
      aria-labelledby="services-heading"
      className="mx-auto max-w-7xl scroll-mt-24 space-y-20 px-5 py-20 sm:px-8 sm:py-24 lg:space-y-28 lg:px-10 lg:py-28"
    >
      <div>
        <header className="mb-10 grid gap-5 lg:grid-cols-2 lg:items-end">
          <PageHeading id="services-heading" className="text-4xl font-semibold tracking-tight sm:text-5xl">
            Smart Contract Security
          </PageHeading>
          <p className="max-w-md text-sm leading-6 text-slate-300 lg:justify-self-end">
            Analyze Solidity contracts and review the results in context.
            SolGuard’s planned patching and verification features will extend
            that workflow to code changes and follow-up checks.
          </p>
        </header>

        <div className="grid gap-6 sm:grid-cols-2 xl:grid-cols-3 xl:gap-8">
          {capabilities.map(({ title, icon: Icon, description, details, planned }) => (
            <article key={title} className={`${panel} flex flex-col p-6 sm:p-8`}>
              <div className="mb-6 flex items-center justify-between gap-3">
                <span className="rounded-lg bg-[#43d9bd]/10 p-2.5 text-[#43d9bd]">
                  <Icon aria-hidden="true" />
                </span>
                {planned && (
                  <span className="rounded-full border border-white/[0.15] px-2.5 py-1 text-xs text-slate-300">
                    Planned
                  </span>
                )}
              </div>
              <SectionHeading className="text-lg font-semibold">{title}</SectionHeading>
              <p className="mt-2 text-sm leading-6 text-slate-300">{description}</p>
              <ul className="mt-6 space-y-3 border-t border-white/10 pt-5 text-sm text-slate-300">
                {details.map((detail) => (
                  <li key={detail} className="flex gap-3 leading-6">
                    <FiArrowRight aria-hidden="true" className="mt-1 shrink-0 text-[#43d9bd]" />
                    {detail}
                  </li>
                ))}
              </ul>
            </article>
          ))}
        </div>
      </div>

      <section aria-labelledby="research-heading">
        <header className="mx-auto mb-9 max-w-2xl text-center">
          <SectionHeading id="research-heading" className="text-3xl font-semibold tracking-tight sm:text-4xl">
            Research Contributions
          </SectionHeading>
          <p className="mt-4 text-sm leading-6 text-slate-300 sm:text-base">
            Our research connects Solidity analysis with source-level review
            and explores how to verify proposed fixes.
          </p>
        </header>

        <div className="grid gap-6 sm:grid-cols-2 xl:grid-cols-4">
          {researchContributions.map(({ title, icon: Icon, description }) => (
            <article key={title} className={`${panel} p-6`}>
              <span className="mb-4 inline-flex rounded-lg bg-[#43d9bd]/10 p-2.5 text-[#43d9bd]">
                <Icon aria-hidden="true" />
              </span>
              <ResearchCardHeading className="text-base font-semibold">{title}</ResearchCardHeading>
              <p className="mt-2 text-sm leading-6 text-slate-300">{description}</p>
            </article>
          ))}
        </div>
      </section>

      <section
        aria-labelledby="workflow-heading"
        className={`${panel} grid gap-8 p-6 sm:p-10 lg:grid-cols-2 lg:gap-12 lg:p-12 lg:items-center`}
      >
        <div>
          <SectionHeading id="workflow-heading" className="text-3xl font-semibold tracking-tight">
            From source code to a scan report
          </SectionHeading>
          <p className="mt-4 max-w-md text-sm leading-6 text-slate-300">
            Start with a Solidity contract. Review what the scanner flags,
            then export the results for a teammate or a follow-up review.
          </p>
        </div>
        <div className="rounded-xl border border-white/10 bg-[#080f13]/70 p-5 font-mono text-sm">
          <div className="mb-4 flex items-center gap-2 border-b border-white/10 pb-3 text-[#43d9bd]">
            <FiTerminal aria-hidden="true" /> Current scan workflow
          </div>
          <ol className="space-y-3 text-slate-300">
            <li>Open a Solidity contract</li>
            <li>Run the analysis</li>
            <li>Review findings alongside the source</li>
            <li>Export the PDF report</li>
          </ol>
        </div>
      </section>

      <section aria-labelledby="stages-heading">
        <SectionHeading id="stages-heading" className="mb-10 text-center text-3xl font-semibold tracking-tight">
          Contract Security Workflow
        </SectionHeading>
        <div className={`${panel} overflow-x-auto`}>
          <table aria-labelledby="stages-heading" className="w-full min-w-[36rem] text-left text-sm">
            <thead className="bg-white/5 text-slate-200">
              <tr>
                {["Stage", "Input", "Output", "Availability"].map((column) => (
                  <th key={column} scope="col" className="px-5 py-4 font-medium">{column}</th>
                ))}
              </tr>
            </thead>
            <tbody className="divide-y divide-white/10">
              {workflow.map(({ step, input, output, planned }) => (
                <tr key={step}>
                  <th scope="row" className="px-5 py-4 font-medium">{step}</th>
                  <td className="px-5 py-4 text-slate-300">{input}</td>
                  <td className="px-5 py-4 text-slate-300">{output}</td>
                  <td className={`px-5 py-4 ${planned ? "text-slate-300" : "text-[#43d9bd]"}`}>
                    {planned ? "Planned" : "Available"}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>

      <section
        aria-labelledby="scan-heading"
        className={`${panel} flex flex-col gap-7 p-6 sm:p-10 md:flex-row md:items-center md:justify-between`}
      >
        <div>
          <SectionHeading id="scan-heading" className="text-2xl font-semibold tracking-tight">
            Scan a Solidity contract
          </SectionHeading>
          <p className="mt-2 text-sm leading-6 text-slate-300">
            Open Live Scan to analyze a contract and review the findings.
          </p>
        </div>
        <Link to="/home" className={`${primary} shrink-0`}>
          Open Live Scan <FiArrowRight aria-hidden="true" />
        </Link>
      </section>
    </section>
  );
}
