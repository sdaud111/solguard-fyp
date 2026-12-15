const styles = {
  page: "flex-1 px-8 py-16",
  heading: "mb-4 text-3xl font-bold",
  text: "text-base leading-6 text-slate-300",
};

export default function Admin() {
  return (
    <div className={styles.page}>
      <h1 className={styles.heading}>Admin</h1>
      <p className={styles.text}>
        Administration tools will appear here.
      </p>
    </div>
  );
}