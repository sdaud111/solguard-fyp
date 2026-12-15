import { FaGoogle } from "react-icons/fa";

const styles = {
  container:
    "flex flex-col gap-6 shadow-sm p-12 rounded-4xl justify-center items-center bg-[#1c1c1e] text-white",
  header: "flex flex-col gap-2 items-center",
  title: "text-2xl font-bold",
  subtitle: "text-slate-300",
  form: "flex flex-col gap-12",
  fields: "flex flex-col gap-4",
  field: "flex flex-col",
  label: "text-[1.2rem]",
  input: "w-80 border-slate-300 border-2 h-8 rounded-md p-2",
  submit:
    "bg-[rgb(13,93,86)] text-white rounded-md py-2 cursor-pointer hover:bg-[rgba(13,93,86,0.9)]",
  googleButton:
    "flex gap-2 items-center justify-center border-2 border-slate-300 py-2 rounded-md self-stretch",
  googleIcon: "w-8",
  googleIconSize: 18,
};

export default function Auth({ type }) {
  const isSignup = type === "Sign up";

  return (
    <div className={styles.container}>
      <div className={styles.header}>
        <h1 className={styles.title}>{type}</h1>
        <p className={styles.subtitle}>
          {isSignup
            ? "Enter your details to create an account"
            : "Enter your details to sign in"}
        </p>
      </div>

      <form
        className={styles.form}
        onSubmit={(event) => event.preventDefault()}
      >
        <div className={styles.fields}>
          <div className={styles.field}>
            <label htmlFor="email" className={styles.label}>
              Email
            </label>
            <input
              id="email"
              name="email"
              type="email"
              autoComplete="email"
              className={styles.input}
            />
          </div>

          <div className={styles.field}>
            <label htmlFor="password" className={styles.label}>
              Password
            </label>
            <input
              id="password"
              name="password"
              type="password"
              autoComplete={isSignup ? "new-password" : "current-password"}
              className={styles.input}
            />
          </div>
        </div>

        <button type="submit" className={styles.submit}>
          {type}
        </button>
      </form>

      <button type="button" className={styles.googleButton}>
        <FaGoogle className={styles.googleIcon} size={styles.googleIconSize} />
        {isSignup ? "Sign up with Google" : "Login with Google"}
      </button>
    </div>
  );
}
