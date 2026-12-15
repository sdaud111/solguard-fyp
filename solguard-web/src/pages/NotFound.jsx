import { Link } from "react-router-dom";

const styles = {
  page:
    "flex flex-1 flex-col items-center justify-center gap-6 px-8 py-16 text-center",
  heading: "text-4xl font-bold",
  text: "text-base text-slate-300",
  link:
    "rounded-lg bg-[#0d5d56] px-6 py-3 text-white hover:bg-[#0d5d56]/90",
};

export default function NotFound() {
  return (
    <div className={styles.page}>
      <h1 className={styles.heading}>Page not found</h1>
      <p className={styles.text}>
        The page you requested does not exist.
      </p>
      <Link to="/" className={styles.link}>
        Back to landing page
      </Link>
    </div>
  );
}