import Logo from "../assets/logo.png";
import {
  FaFacebookF,
  FaInstagram,
  FaYoutube,
  FaLinkedinIn,
} from "react-icons/fa";

export const siteContent = {
  name: "SolGuard",
  logo: Logo,
  homeHref: "/",
  copyright: "All rights reserved.",

  contact: {
    heading: "Contact",
    address: "School of Electrical Engineering & Computer Sciences",
    phone: "+92 333 3030303",
    email: "queries@thelockbox.com",
  },
};

export const navigationItems = [
  {
    id: "home",
    label: "Home",
    footerLabel: "Home",
    href: "/",
  },
  {
    id: "services",
    label: "Services",
    footerLabel: "Our Services",
    href: "/services",
  },
  {
    id: "about",
    label: "About",
    footerLabel: "About Us",
    href: "/about",
  },
  {
    id: "contact",
    label: "Contact Us",
    footerLabel: "Contact Us",
    href: "/contact",
  },
  {
    id: "faqs",
    label: "FAQs",
    footerLabel: "FAQs",
    href: "/faqs",
  },
];

export const authLinks = [
  {
    label: "Live Scan",
    footerLabel: "Login",
    href: "/login",
    variant: "solid",
  },
];

export const legalLinks = [
  {
    label: "Privacy",
    footerLabel: "Privacy Policy",
    href: "/privacy",
  },
  {
    label: "Terms",
    footerLabel: "Terms & Conditions",
    href: "/terms",
  },
];

export const footerGroups = [
  {
    heading: "Quick Links",
    links: navigationItems.map((item) => ({
      label: item.footerLabel,
      href: item.href,
    })),
  },
  {
    heading: "Resources & Support",
    links: [
      ...authLinks.map((item) => ({
        label: item.footerLabel,
        href: item.href,
      })),
      {
        label: "Help & Support",
        href: "/contact",
      },
      ...legalLinks.map((item) => ({
        label: item.footerLabel,
        href: item.href,
      })),
    ],
  },
];

export const socialPlatforms = [
  {
    key: "facebook",
    label: "Facebook",
    icon: FaFacebookF,
    href: "",
  },
  {
    key: "instagram",
    label: "Instagram",
    icon: FaInstagram,
    href: "",
  },
  {
    key: "youtube",
    label: "YouTube",
    icon: FaYoutube,
    href: "",
  },
  {
    key: "linkedin",
    label: "LinkedIn",
    icon: FaLinkedinIn,
    href: "",
  },
];