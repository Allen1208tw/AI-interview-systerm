import { type FormEvent, useEffect, useState } from "react";

import { apiRequest } from "../auth/api";

type Member = { id: number; email: string; role: "owner" | "member"; status: string };
type SmtpStatus = {
  configured: boolean;
  host?: string | null;
  port?: number | null;
  username?: string | null;
  sender_email?: string | null;
  use_tls?: boolean;
  has_password: boolean;
  last_test_succeeded: boolean;
};

export function AdminPanel({ onSessionRevoked }: { onSessionRevoked: () => void }) {
  const [members, setMembers] = useState<Member[]>([]);
  const [smtp, setSmtp] = useState<SmtpStatus | null>(null);
  const [message, setMessage] = useState("");

  useEffect(() => {
    Promise.all([
      apiRequest<Member[]>("/api/v1/admin/members"),
      apiRequest<SmtpStatus>("/api/v1/admin/smtp"),
    ])
      .then(([memberRows, smtpStatus]) => {
        setMembers(memberRows);
        setSmtp(smtpStatus);
      })
      .catch((error: unknown) => setMessage(error instanceof Error ? error.message : "讀取失敗"));
  }, []);

  async function toggleMember(member: Member) {
    const status = member.status === "active" ? "suspended" : "active";
    const updated = await apiRequest<Member>(`/api/v1/admin/members/${member.id}`, {
      method: "PATCH",
      body: JSON.stringify({ status }),
    });
    setMembers((current) => current.map((row) => (row.id === updated.id ? updated : row)));
  }

  async function configureSmtp(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const values = new FormData(event.currentTarget);
    try {
      const updated = await apiRequest<SmtpStatus>("/api/v1/admin/smtp", {
        method: "PUT",
        body: JSON.stringify({
          current_password: values.get("current_password"),
          host: values.get("host"),
          port: Number(values.get("port")),
          username: values.get("username"),
          password: values.get("password"),
          sender_email: values.get("sender_email"),
          use_tls: values.get("use_tls") === "on",
        }),
      });
      setSmtp(updated);
      setMessage("SMTP 測試成功並已安全保存");
      event.currentTarget.reset();
    } catch (error) {
      setMessage(error instanceof Error ? error.message : "SMTP 設定失敗");
    }
  }

  async function deleteSmtp(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const values = new FormData(event.currentTarget);
    try {
      await apiRequest("/api/v1/admin/smtp", {
        method: "DELETE",
        body: JSON.stringify({ current_password: values.get("current_password") }),
      });
      setSmtp({ configured: false, has_password: false, last_test_succeeded: false });
      setMessage("SMTP 設定已刪除，新會員註冊已暫停");
      event.currentTarget.reset();
    } catch (error) {
      setMessage(error instanceof Error ? error.message : "SMTP 刪除失敗");
    }
  }

  async function revokeSessions(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const values = new FormData(event.currentTarget);
    try {
      await apiRequest("/api/v1/auth/sessions/revoke-all", {
        method: "POST",
        body: JSON.stringify({ current_password: values.get("current_password") }),
      });
      onSessionRevoked();
    } catch (error) {
      setMessage(error instanceof Error ? error.message : "工作階段撤銷失敗");
    }
  }

  return (
    <section className="admin-area">
      <h2>系統管理</h2>
      <p className="privacy-note">管理介面只提供帳號狀態與系統設定，不提供私人內容讀取功能。</p>
      {message && <p className="notice">{message}</p>}
      <section className="panel">
        <h3>會員狀態</h3>
        <ul>
          {members.map((member) => (
            <li key={member.id} className="member-row">
              <span>{member.email}</span>
              <span>{member.role === "owner" ? "擁有者" : member.status === "active" ? "使用中" : "已停用"}</span>
              {member.role === "member" && (
                <button type="button" onClick={() => void toggleMember(member)}>
                  {member.status === "active" ? "停用" : "啟用"}
                </button>
              )}
            </li>
          ))}
        </ul>
      </section>
      <section className="panel">
        <h3>電子郵件服務</h3>
        <p>{smtp?.last_test_succeeded ? "SMTP 已通過測試" : "SMTP 尚未通過測試"}</p>
        <form aria-label="SMTP 設定" onSubmit={configureSmtp}>
          <label>SMTP 主機<input name="host" defaultValue={smtp?.host ?? ""} required /></label>
          <label>連接埠<input name="port" type="number" defaultValue={smtp?.port ?? 587} required /></label>
          <label>帳號<input name="username" defaultValue={smtp?.username ?? ""} /></label>
          <label>寄件信箱<input name="sender_email" type="email" defaultValue={smtp?.sender_email ?? ""} required /></label>
          <label>SMTP 密碼<input name="password" type="password" required /></label>
          <label className="checkbox"><input name="use_tls" type="checkbox" defaultChecked={smtp?.use_tls ?? true} />使用 TLS</label>
          <label>目前的擁有者密碼<input name="current_password" type="password" required /></label>
          <button type="submit">測試並保存</button>
        </form>
        {smtp?.configured && (
          <form aria-label="刪除 SMTP 設定" onSubmit={deleteSmtp}>
            <label>目前的擁有者密碼<input name="current_password" type="password" required /></label>
            <button type="submit" className="danger-button">刪除 SMTP 設定</button>
          </form>
        )}
      </section>
      <section className="panel">
        <h3>登入安全</h3>
        <p>撤銷後，所有裝置都必須重新登入。</p>
        <form aria-label="撤銷所有工作階段" onSubmit={revokeSessions}>
          <label>目前的擁有者密碼<input name="current_password" type="password" required /></label>
          <button type="submit" className="danger-button">撤銷所有工作階段</button>
        </form>
      </section>
    </section>
  );
}
