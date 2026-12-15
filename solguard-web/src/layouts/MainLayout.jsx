import { Outlet } from "react-router-dom";
import Navbar from "../components/Navbar";
import Footer from "../components/Footer";

const styles = {
  layout: "min-h-screen text-white",
  content:
    "min-h-screen pt-24 bg-[radial-gradient(ellipse_at_0%_110%,rgba(13,93,86,0.9)_0%,transparent_45%),radial-gradient(ellipse_at_100%_110%,rgba(13,93,86,0.9)_0%,transparent_45%),linear-gradient(to_bottom,#020314_0%,#050511_75%,#07332f_95%,#0d5d56_110%)]",
  page: "flex min-h-[calc(100vh-6rem)] flex-col",
};

export default function MainLayout() {
  return (
    <div className={styles.layout}>
      <Navbar />

      <main className={styles.content}>
        <div className={styles.page}>
          <Outlet />
        </div>
      </main>

      <Footer />
    </div>
  );
}