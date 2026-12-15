import { useState } from "react";
import { FaGoogle } from "react-icons/fa";
import { authClient } from "../../lib/auth-client";
import { useNavigate } from "react-router-dom";

const styles = {
  page: "flex flex-1 items-center justify-center px-6 py-16",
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

export default function Signup() {
  const [email, setEmail] = useState("");
  const [name, setName] = useState("");
  const [password, setPassword] = useState("");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");

  const navigate = useNavigate();

  const handleSubmit = async (e) => {
    e.preventDefault();

    const { data, error } = await authClient.signUp.email(
      {
        email, // user email address
        password, // user password -> min 8 characters by default
        name, // user display name
        callbackURL: "/dashboard", // A URL to redirect to after the user verifies their email (optional)
      },
      {
        onRequest: (ctx) => {
          setLoading(true);
        },
        onSuccess: (ctx) => {
          navigate("/dashboard", { replace: true });
        },
        onError: (ctx) => {
          setLoading(false);
          // display the error message
          setError(ctx.error.message);
        },
      },
    );
  };

  return (
    <div className={styles.page}>
      <div className={styles.container}>
        <div className={styles.header}>
          <h1 className={styles.title}>Signup</h1>
          <p className={styles.subtitle}>
            Enter your details to create an account
          </p>
        </div>

        <form className={styles.form} onSubmit={(e) => handleSubmit(e)}>
          <div className={styles.fields}>
            <div className={styles.field}>
              <label htmlFor="name" className={styles.label}>
                Name
              </label>
              <input
                id="name"
                name="name"
                type="text"
                autoComplete="text"
                value={name}
                onChange={(e) => setName(e.target.value)}
                className={styles.input}
                minLength={3}
                required
              />
            </div>

            <div className={styles.field}>
              <label htmlFor="email" className={styles.label}>
                Email
              </label>
              <input
                id="email"
                name="email"
                type="email"
                autoComplete="email"
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                className={styles.input}
                required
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
                autoComplete="new-password"
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                className={styles.input}
                minLength={8}
                required
              />
            </div>
          </div>

          {error && <p>{error}</p>}

          <button type="submit" className={styles.submit}>
            {loading ? (
              <span className="inline-block size-5 animate-spin rounded-full border-2 border-white/30 border-t-white" />
            ) : (
              "Sign up"
            )}
          </button>
        </form>

        <button type="button" className={styles.googleButton}>
          <FaGoogle
            className={styles.googleIcon}
            size={styles.googleIconSize}
          />
          Signup with Google
        </button>
      </div>
    </div>
  );
}
