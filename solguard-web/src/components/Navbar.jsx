import { useEffect, useState } from "react";
import { useLocation } from "react-router-dom";

import BrandLogo from "./BrandLogo";
import UnderlineLink from "./UnderlineLink";
import { navigationItems, authLinks } from "../config/siteContent";

const styles = {
  text: "text-base leading-6",
  menuText: "text-base leading-6",
  header:
    "fixed inset-x-0 top-0 z-50 flex h-24 items-center justify-between border-b border-white/10 bg-black/70 px-8 text-white backdrop-blur-md",
  logo: "h-18",
  navigation: "flex gap-8 rounded-full border-2 border-[#ffffff40] px-4 py-2",
  authContainer: "flex items-center gap-4",
  authLink:
    "rounded-lg py-4 text-white transition-colors duration-500 ease-linear",
  solid:
    "border border-[#0d5d56] bg-[#0d5d56] px-12 hover:bg-transparent focus-visible:bg-transparent",
  plain: "bg-transparent px-8 hover:bg-[#0d5d56] focus-visible:bg-[#0d5d56]",
};

export default function Navbar() {
  const { pathname } = useLocation();
  const isLandingPage = pathname === "/";
  const [activeSection, setActiveSection] = useState("home");

  useEffect(() => {
    if (!isLandingPage) return;

    function updateActiveSection() {
      let currentSection = "home";

      for (const { id } of navigationItems) {
        const section = document.getElementById(id);

        if (section && section.getBoundingClientRect().top <= 98) {
          currentSection = id;
        }
      }

      setActiveSection(currentSection);
    }

    updateActiveSection();

    window.addEventListener("scroll", updateActiveSection, {
      passive: true,
    });
    window.addEventListener("resize", updateActiveSection);

    return () => {
      window.removeEventListener("scroll", updateActiveSection);
      window.removeEventListener("resize", updateActiveSection);
    };
  }, [isLandingPage]);

  return (
    <header className={`${styles.header} ${styles.text}`}>
      <BrandLogo href="/" className={styles.logo} />

      <nav aria-label="Main navigation" className={styles.navigation}>
        {navigationItems.map((item) => (
          <UnderlineLink
            key={item.id}
            label={item.label}
            href={isLandingPage ? `#${item.id}` : item.href}
            active={
              isLandingPage ? activeSection === item.id : pathname === item.href
            }
            variant="menu"
            textClassName={styles.menuText}
          />
        ))}
      </nav>

      <div className={styles.authContainer}>
        {authLinks.map((item) => (
          <a
            key={item.href}
            href={item.href}
            className={`${styles.authLink} ${styles.text} ${
              item.variant === "solid" ? styles.solid : styles.plain
            }`}
          >
            {item.label}
          </a>
        ))}
      </div>
    </header>
  );
}
