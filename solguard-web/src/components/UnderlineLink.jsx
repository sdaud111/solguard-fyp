import { FaChevronRight } from "react-icons/fa";

const styles = {
  text: "text-base leading-6",
  link: "group inline-flex w-fit cursor-pointer items-center gap-3 text-white",
  menu: "justify-center rounded-xl px-4 py-2",
  footer: "py-1",
  arrow: "shrink-0",
  menuLabel: "relative whitespace-nowrap",
  footerLabel: "relative pb-2",
  underline:
    "absolute left-0 w-full rounded-full transition-colors duration-500 ease-linear group-hover:bg-[#0d5d56] group-focus-visible:bg-[#0d5d56]",
  menuUnderline: "top-full mt-0 h-1",
  footerUnderline: "bottom-0 h-0.5",
  active: "bg-[#0d5d56]",
  inactive: "bg-[#ffffff40]",
};

export default function UnderlineLink({
  label,
  href,
  active = false,
  variant = "footer",
  showArrow = false,
  textClassName = styles.text,
}) {
  const isMenu = variant === "menu";

  return (
    <a
      href={href}
      aria-current={active ? "location" : undefined}
      className={`${styles.link} ${textClassName} ${
        isMenu ? styles.menu : styles.footer
      }`}
    >
      {showArrow && (
        <FaChevronRight aria-hidden="true" className={styles.arrow} />
      )}

      <span className={isMenu ? styles.menuLabel : styles.footerLabel}>
        {label}

        <span
          aria-hidden="true"
          className={`${styles.underline} ${
            isMenu ? styles.menuUnderline : styles.footerUnderline
          } ${active ? styles.active : styles.inactive}`}
        />
      </span>
    </a>
  );
}