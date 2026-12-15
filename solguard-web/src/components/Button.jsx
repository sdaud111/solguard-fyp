const styles = {
  base: "inline-flex items-center justify-center gap-2 rounded-lg px-8 py-4 text-[14px] tracking-wide text-white cursor-pointer transition-colors duration-500 ease-linear",
  solid:
    "border border-[#0d5d56] bg-[#0d5d56] hover:bg-transparent focus-visible:bg-transparent",
  plain:
    "border border-[#0d5d56] bg-transparent hover:bg-[#0d5d56] focus-visible:bg-[#0d5d56]",
};

export default function Button({
  children,
  variant = "solid",
  icon,
  onClick,
  type = "button",
}) {
  return (
    <button
      type={type}
      onClick={onClick}
      className={`${styles.base} ${
        variant === "plain" ? styles.plain : styles.solid
      }`}
    >
      {icon && (
        <span
            aria-hidden="true"
            className="inline-flex text-[1em] [&>svg]:h-[1em] [&>svg]:w-[1em]"
        >
            {icon}
        </span>
        )}
      {children}
    </button>
  );
}