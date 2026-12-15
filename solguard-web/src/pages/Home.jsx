const styles = {
  page: "flex-1 px-8 py-16",
  heading: "mb-4 text-3xl font-bold",
  text: "text-base leading-6 text-slate-300",
};

export default function Home() {
  return (
    <div className={styles.page}>
      <h1 className={styles.heading}>Home</h1>
      <p className={styles.text}>
        Your secure file-sharing workspace will appear here.
      </p>
    </div>
  );
}