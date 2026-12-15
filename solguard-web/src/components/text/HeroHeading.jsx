const styles = {
    greenText: "text-[#43d9bd]",
    heading: "text-center text-7xl font-semibold tracking-tight leading-tight text-white"
}

export function GreenText({ children }) {
    return <span className={styles.greenText}>{children}</span>
}

export default function HeroHeading({ children }) {
    return (
        <h1 className={styles.heading}>{children}</h1>
    );
}