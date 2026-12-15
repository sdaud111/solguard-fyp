const styles = {
  text: "text-lg sm:text-xl font-light text-gray-400 leading-relaxed tracking-wide text-center",
};

export default function NormalText({ children }) {
  return <p className={styles.text}>{children}</p>;
}