const styles = {
  link:
    "group flex cursor-pointer items-center justify-center rounded-xl px-4 py-2",
  label: "relative whitespace-nowrap",
  underline:
    "absolute left-0 top-full mt-0 h-1 w-full rounded-full transition-colors duration-500 ease-linear group-hover:bg-[#0d5d56] group-focus-visible:bg-[#0d5d56]",
  active: "bg-[#0d5d56]",
  inactive: "bg-[#ffffff40]",
};

export default function MenuItem({ label, href, active = false }) {
  return (
    <a
      href={href}
      aria-current={active ? "location" : undefined}
      className={styles.link}
    >
      <span className={styles.label}>
        {label}

        <span
          aria-hidden="true"
          className={`${styles.underline} ${
            active ? styles.active : styles.inactive
          }`}
        />
      </span>
    </a>
  );
}