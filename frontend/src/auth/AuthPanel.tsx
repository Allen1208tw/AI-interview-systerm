import { type FormEvent, useState } from "react";

import { apiRequest, type Account } from "./api";

type Mode = "login" | "register";

export function AuthPanel({ onAuthenticated }: { onAuthenticated: (user: Account) => void }) {
  const [mode, setMode] = useState<Mode>("login");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [message, setMessage] = useState("");
  const [busy, setBusy] = useState(false);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setBusy(true);
    setMessage("");
    try {
      if (mode === "login") {
        onAuthenticated(
          await apiRequest<Account>("/api/v1/auth/login", {
            method: "POST",
            body: JSON.stringify({ email, password }),
          }),
        );
      } else if (mode === "register") {
        await apiRequest("/api/v1/auth/register/request", {
          method: "POST",
          body: JSON.stringify({ email, password }),
        });
        setMode("login");
        setMessage("帳號已建立，現在可以登入");
      }
    } catch (error) {
      setMessage(error instanceof Error ? error.message : "操作失敗");
    } finally {
      setBusy(false);
    }
  }

  const title = {
    login: "會員登入",
    register: "建立帳號",
  }[mode];
  const submitLabel = mode === "login" ? "登入" : title;

  return (
    <section className="panel auth-panel" aria-labelledby="auth-title">
      <h2 id="auth-title">{title}</h2>
      {message && <p className="notice">{message}</p>}
      <form aria-label={mode === "register" ? "註冊" : title} onSubmit={submit}>
        <label>
          電子郵件
          <input
            type="email"
            autoComplete="email"
            required
            value={email}
            onChange={(event) => setEmail(event.target.value)}
          />
        </label>
        {(mode === "login" || mode === "register") && (
          <label>
            密碼
            <input
              type="password"
            autoComplete={mode === "login" ? "current-password" : "new-password"}
              minLength={8}
              required
              value={password}
              onChange={(event) => setPassword(event.target.value)}
            />
          </label>
        )}
        <button type="submit" disabled={busy}>
          {busy ? "處理中…" : submitLabel}
        </button>
      </form>
      <div className="auth-actions">
        {mode !== "login" ? (
          <button type="button" className="text-button" onClick={() => setMode("login")}>
            返回登入
          </button>
        ) : (
          <>
            <button type="button" className="text-button" onClick={() => setMode("register")}>
              建立帳號
            </button>
          </>
        )}
      </div>
    </section>
  );
}
