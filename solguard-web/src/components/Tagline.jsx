const styles = {
    container: "self-center flex flex-row items-center px-4 py-4 gap-3 rounded-3xl bg-[#1c1c1e]/80 w-fit shadow shadow-sm",
    text: "text-[14px] font-normal uppercase tracking-wider",
    bullet: "h-2.5 w-2.5 bg-current rounded-full shrink-0"
}

export default function Tagline({ children }, color="#43d9bd", isBullet=true) {
    return (
        <div
        className={styles.container} style={{ color }}>
            {isBullet && <span className={styles.bullet} aria-hidden="true" />}
            <span className={styles.text}>{children}</span>
        </div>
    );
}