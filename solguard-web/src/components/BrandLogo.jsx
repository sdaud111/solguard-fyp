import { siteContent } from "../config/siteContent";

const styles = {
  link: "inline-block shrink-0",
  image: "w-auto object-contain",
  defaultSize: "h-16",
};

export default function BrandLogo({
  href = siteContent.homeHref,
  className = styles.defaultSize,
}) {
  return (
    <a href={href} className={styles.link}>
      <img
        src={siteContent.logo}
        alt={`${siteContent.name} home`}
        className={`${styles.image} ${className}`}
      />
    </a>
  );
}