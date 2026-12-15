import { FiUser } from "react-icons/fi";
import BinaryBackground from "../components/BinaryBackground";

const team = [
  {
    id: "daud",
    name: "Daud Shafi Khan",
    role: "Security Research",
    description: "Studies smart contract security patterns and how to evaluate whether a proposed fix addresses the underlying issue.",
    photo: null,
  },
  {
    id: "member-2",
    name: "Muhammad Ahmad Raza",
    role: "Solidity Analysis",
    description: "Works on the Solidity scan pipeline, from reading contract source to presenting findings in context.",
    photo: null,
  },
  {
    id: "member-3",
    name: "Huma Ejaz",
    role: "Frontend & Developer Experience",
    description: "Designs the experience for running scans, navigating findings, and reviewing results.",
    photo: null,
  },
];

const animationStyles = `
  @keyframes solguard-team-enter {
    from {
      opacity: 0;
      transform: translateY(16px);
    }
    to {
      opacity: 1;
      transform: translateY(0);
    }
  }

  @media (prefers-reduced-motion: no-preference) {
    .solguard-team-card {
      animation: solguard-team-enter 550ms cubic-bezier(.2, .7, .3, 1)
        var(--team-card-delay, 0ms) both;
    }
  }
`;

export function AboutContent({ sectionId = "about", embedded = false }) {
  const Heading = embedded ? "h2" : "h1";
  const NameHeading = embedded ? "h3" : "h2";
  const headingId = `${sectionId}-heading`;

  return (
    <section
      id={sectionId}
      aria-labelledby={headingId}
      className="mx-auto max-w-7xl scroll-mt-24 px-5 py-20 sm:px-8 sm:py-28"
    >
      <style>{animationStyles}</style>

      <header className="mx-auto mb-12 max-w-2xl text-center sm:mb-16">
        <Heading id={headingId} className="text-4xl font-semibold tracking-tight sm:text-5xl">
          About Us
        </Heading>
        <p className="mt-5 text-base leading-7 text-slate-300">
          We’re the team behind solGuard. We build tools to help Solidity
          developers review security findings and investigate issues before deployment.
        </p>
      </header>

      <ul className="mx-auto grid max-w-sm gap-y-8 sm:max-w-3xl sm:grid-cols-2 sm:gap-x-10 lg:max-w-none lg:grid-cols-3 xl:gap-x-14">
        {team.map(({ id, name, role, description, photo }, index) => (
          <li
            key={id}
            className="solguard-team-card"
            style={{ "--team-card-delay": `${index * 110}ms` }}
          >
            <article className="group h-full rounded-2xl border border-white/10 bg-[#101c21]/[0.55] p-5 transition-colors hover:border-[#43d9bd]/40 sm:p-6">
              <div className="relative isolate grid aspect-[4/5] place-items-center overflow-hidden rounded-xl border border-white/10 bg-[#080f13]/60">
                {photo ? (
                  <img
                    src={photo}
                    alt=""
                    loading="lazy"
                    className="absolute inset-0 h-full w-full object-cover motion-safe:transition-transform motion-safe:duration-500 motion-safe:group-hover:scale-105"
                  />
                ) : (
                  <div aria-hidden="true" className="relative grid place-items-center">
                    <div className="absolute h-28 w-28 rounded-full border border-dashed border-[#43d9bd]/30 motion-safe:transition-transform motion-safe:duration-700 motion-safe:group-hover:rotate-45 motion-safe:group-hover:scale-110" />
                    <div className="grid h-20 w-20 place-items-center rounded-full border border-[#43d9bd]/25 bg-[#43d9bd]/10 text-3xl text-[#43d9bd]">
                      <FiUser />
                    </div>
                  </div>
                )}
              </div>

              <div className="px-1 pb-4 pt-6">
                <NameHeading className="text-xl font-semibold">{name}</NameHeading>
                <p className="mt-1.5 text-sm leading-6 text-[#43d9bd]">{role}</p>
                <p className="mt-5 border-t border-white/10 pt-4 text-sm leading-7 text-slate-300">
                  {description}
                </p>
              </div>
            </article>
          </li>
        ))}
      </ul>
    </section>
  );
}

export default function About() {
  return (
    <div className="relative isolate flex-1 text-white">
      <BinaryBackground color="#43d9bd" spacing={20} radius={200} />
      <div className="relative z-10">
        <AboutContent />
      </div>
    </div>
  );
}
