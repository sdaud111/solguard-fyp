const styles = {
  container:
    "flex flex-wrap items-center justify-between gap-4 w-full rounded-lg border border-white/5 bg-black/20 px-4 py-8 font-mono text-md",
  label: "flex items-center gap-2 text-[#43d9bd]",
  value: "text-gray-400 break-all",
  status:
    "rounded bg-[#43d9bd]/15 px-2 py-1 text-sm font-semibold uppercase text-[#43d9bd]",
};

export default function VerificationBadge({
  label = "SMART-CONTRACT:",
  value,
  status = "Verified",
}) {
  return (
    <div className={styles.container}>
      <span className={styles.label}>
        <svg
          width="12"
          height="12"
          viewBox="0 0 24 24"
          fill="none"
          stroke="currentColor"
          strokeWidth="1.5"
          aria-hidden="true"
        >
          <rect x="3" y="5" width="18" height="14" rx="1" />
          <path d="m7 9 3 3-3 3M13 15h4" />
        </svg>
        {label}
      </span>

      <span className={styles.value}>{value}</span>

      <span className={styles.status}>{status}</span>
    </div>
  );
}