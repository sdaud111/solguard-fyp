import {
  FaMapMarkerAlt,
  FaPhoneAlt,
  FaEnvelope,
} from "react-icons/fa";

import BrandLogo from "./BrandLogo";
import UnderlineLink from "./UnderlineLink";

import {
  siteContent,
  footerGroups,
  legalLinks,
  socialPlatforms,
} from "../config/siteContent";

const styles = {
  text: "text-sm leading-6",
  heading: "mb-6 text-lg font-semibold",
  contactIcon: "mt-1 shrink-0 text-base",
  socialIcon: "text-lg",
  footer: "border-t border-white/10 bg-[#1c1c1e] text-white",
  container: "mx-auto max-w-[88rem] px-6 lg:px-12",
  grid:
    "grid grid-cols-1 gap-12 py-16 sm:grid-cols-2 lg:grid-cols-4",
  socialContainer: "mt-7 flex flex-wrap gap-3",
  socialButton:
    "flex h-11 w-11 items-center justify-center rounded-full border border-[#ffffff40] bg-transparent text-[#0d5d56] transition-colors duration-500 ease-linear hover:border-[#0d5d56] hover:bg-[#0d5d56] hover:text-white focus-visible:border-[#0d5d56] focus-visible:bg-[#0d5d56] focus-visible:text-white",
  contactList: "space-y-5",
  contactItem: "flex items-start gap-3",
  linkList: "space-y-2",
  bottom:
    "flex flex-col gap-6 border-t border-white/15 py-7 md:flex-row md:items-center md:justify-between",
  legalContainer: "flex flex-wrap items-center gap-6",
};

export default function Footer({
  address = siteContent.contact.address,
  phone = siteContent.contact.phone,
  email = siteContent.contact.email,
  socialLinks = {},
}) {
  const contactItems = [
    {
      key: "address",
      icon: FaMapMarkerAlt,
      label: address,
    },
    {
      key: "phone",
      icon: FaPhoneAlt,
      label: phone,
      href: phone
        ? `tel:${phone.replace(/[^\d+]/g, "")}`
        : undefined,
    },
    {
      key: "email",
      icon: FaEnvelope,
      label: email,
      href: email ? `mailto:${email}` : undefined,
    },
  ];

  return (
    <footer className={`${styles.footer} ${styles.text}`}>
      <div className={styles.container}>
        <div className={styles.grid}>
          <div>
            <BrandLogo />

            <div className={styles.socialContainer}>
              {socialPlatforms.map((platform) => {
                const href = socialLinks[platform.key] || platform.href;
                const Icon = platform.icon;
                const Element = href ? "a" : "button";

                return (
                  <Element
                    key={platform.key}
                    {...(href
                      ? {
                          href,
                          target: "_blank",
                          rel: "noopener noreferrer",
                        }
                      : { type: "button" })}
                    aria-label={platform.label}
                    className={styles.socialButton}
                  >
                    <Icon
                      aria-hidden="true"
                      className={styles.socialIcon}
                    />
                  </Element>
                );
              })}
            </div>
          </div>

          <div>
            <h3 className={styles.heading}>
              {siteContent.contact.heading}
            </h3>

            <ul className={styles.contactList}>
              {contactItems
                .filter((item) => item.label)
                .map(({ key, icon: Icon, label, href }) => (
                  <li key={key} className={styles.contactItem}>
                    <Icon
                      aria-hidden="true"
                      className={styles.contactIcon}
                    />

                    {href ? (
                      <UnderlineLink
                        label={label}
                        href={href}
                        textClassName={styles.text}
                      />
                    ) : (
                      <span className={styles.text}>{label}</span>
                    )}
                  </li>
                ))}
            </ul>
          </div>

          {footerGroups.map((group) => (
            <nav
              key={group.heading}
              aria-label={`Footer ${group.heading}`}
            >
              <h3 className={styles.heading}>{group.heading}</h3>

              <ul className={styles.linkList}>
                {group.links.map((link) => (
                  <li key={link.href}>
                    <UnderlineLink
                      {...link}
                      textClassName={styles.text}
                    />
                  </li>
                ))}
              </ul>
            </nav>
          ))}
        </div>

        <div className={styles.bottom}>
          <p className={styles.text}>
            © {new Date().getFullYear()} {siteContent.name}.{" "}
            {siteContent.copyright}
          </p>

          <div className={styles.legalContainer}>
            {legalLinks.map(({ label, href }) => (
              <UnderlineLink
                key={href}
                label={label}
                href={href}
                textClassName={styles.text}
              />
            ))}
          </div>
        </div>
      </div>
    </footer>
  );
}