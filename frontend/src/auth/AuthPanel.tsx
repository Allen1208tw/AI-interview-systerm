import { type FormEvent, useState } from "react";

import { apiRequest, type Account } from "./api";

type Mode = "login" | "register" | "verify" | "forgot" | "reset";

export function AuthPanel({ onAuthenticated }: { onAuthenticated: (user: Account) => void }) {
  const [mode, setMode] = useState<Mode>("login");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [code, setCode] = useState("");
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
        setMode("verify");
        setMessage("驗證碼已寄出，請在 10 分鐘內輸入");
      } else if (mode === "verify") {
        await apiRequest("/api/v1/auth/register/verify", {
          method: "POST",
          body: JSON.stringify({ email, code }),
        });
        setMode("login");
        setMessage("電子郵件驗證完成，現在可以登入");
      } else if (mode === "forgot") {
        await apiRequest("/api/v1/auth/password/forgot", {
          method: "POST",
          body: JSON.stringify({ email }),
        });
        setMode("reset");
        setMessage("若帳號存在，驗證碼將寄到該信箱");
      } else {
        await apiRequest("/api/v1/auth/password/reset", {
          method: "POST",
          body: JSON.stringify({ email, code, new_password: password }),
        });
        setMode("login");
        setMessage("密碼已重設，請重新登入");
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
    verify: "驗證電子郵件",
    forgot: "忘記密碼",
    reset: "重設密碼",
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
        {(mode === "login" || mode === "register" || mode === "reset") && (
          <label>
            {mode === "reset" ? "新密碼" : "密碼"}
            <input
              type="password"
              autoComplete={mode === "login" ? "current-password" : "new-password"}
              minLength={12}
              required
              value={password}
              onChange={(event) => setPassword(event.target.value)}
            />
          </label>
        )}
        {(mode === "verify" || mode === "reset") && (
          <label>
            六位數驗證碼
            <input
              inputMode="numeric"
              pattern="[0-9]{6}"
              maxLength={6}
              required
              value={code}
              onChange={(event) => setCode(event.target.value)}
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
            <button type="button" className="text-button" onClick={() => setMode("forgot")}>
              忘記密碼
            </button>
          </>
        )}
      </div>
    </section>
  );
}
