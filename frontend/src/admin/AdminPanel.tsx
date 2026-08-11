import { type FormEvent, useEffect, useState } from "react";

import { apiRequest } from "../auth/api";

type Member = { id: number; email: string; role: "owner" | "member"; status: string };
type SharedOpenAIKeyStatus = {
  configured: boolean;
  key_fingerprint: string | null;
  updated_at: string | null;
  last_test_succeeded: boolean | null;
  last_tested_at: string | null;
};
type Backup = {
  id: number;
  kind: "manual" | "daily" | "weekly" | "shutdown";
  created_at: string;
  verified: boolean;
};

const emptyOpenAIKeyStatus: SharedOpenAIKeyStatus = {
  configured: false,
  key_fingerprint: null,
  updated_at: null,
  last_test_succeeded: null,
  last_tested_at: null,
};

function maskedFingerprint(value: string): string {
  return value.length <= 8 ? "已設定" : `${value.slice(0, 7)}…${value.slice(-4)}`;
}

function backupKindLabel(kind: Backup["kind"]): string {
  return { manual: "手動", daily: "每日", weekly: "每週", shutdown: "關機" }[kind];
}

export function AdminPanel({
  onSessionRevoked,
  ownerEmail = "",
}: {
  onSessionRevoked: () => void;
  ownerEmail?: string;
}) {
  const [members, setMembers] = useState<Member[]>([]);
  const [selectedMemberId, setSelectedMemberId] = useState<number | null>(null);
  const [openaiKey, setOpenaiKey] = useState<SharedOpenAIKeyStatus | null>(null);
  const [keyBusy, setKeyBusy] = useState(false);
  const [keyStatusLoading, setKeyStatusLoading] = useState(true);
  const [keyStatusError, setKeyStatusError] = useState("");
  const [keyMessage, setKeyMessage] = useState("");
  const [message, setMessage] = useState("");
  const [backups, setBackups] = useState<Backup[]>([]);
  const [backupBusy, setBackupBusy] = useState(false);

  async function refreshBackups() {
    try {
      const rows = await apiRequest<Backup[]>("/api/v1/admin/backups");
      setBackups(Array.isArray(rows) ? rows : []);
    } catch (error) {
      setMessage(error instanceof Error ? error.message : "無法取得備份清單");
    }
  }

  async function refreshOpenAiKeyStatus() {
    setKeyStatusLoading(true);
    try {
      setOpenaiKey(await apiRequest<SharedOpenAIKeyStatus>("/api/v1/admin/openai-key"));
      setKeyStatusError("");
    } catch (error) {
      setOpenaiKey(null);
      setKeyStatusError(error instanceof Error ? error.message : "無法讀取共用 Key 狀態");
    } finally {
      setKeyStatusLoading(false);
    }
  }

  useEffect(() => {
    Promise.all([
      apiRequest<Member[]>("/api/v1/admin/members"),
    ])
      .then(([memberRows]) => {
        setMembers(memberRows);
        setSelectedMemberId((current) => current ?? memberRows[0]?.id ?? null);
      })
      .catch((error: unknown) => setMessage(error instanceof Error ? error.message : "讀取失敗"));
    void Promise.resolve().then(refreshOpenAiKeyStatus);
    void Promise.resolve().then(refreshBackups);
  }, []);

  async function createBackup(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const values = new FormData(event.currentTarget);
    setBackupBusy(true);
    try {
      await apiRequest<Backup>("/api/v1/admin/backups", {
        method: "POST",
        body: JSON.stringify({ current_password: values.get("backup_current_password") }),
      });
      event.currentTarget.reset();
      await refreshBackups();
      setMessage("已建立並驗證加密備份。備份不包含帳號、登入、API Key 或 GitHub 授權資料。");
    } catch (error) {
      setMessage(error instanceof Error ? error.message : "建立備份失敗");
    } finally {
      setBackupBusy(false);
    }
  }

  async function restoreBackup(event: FormEvent<HTMLFormElement>, backup: Backup) {
    event.preventDefault();
    const values = new FormData(event.currentTarget);
    setBackupBusy(true);
    try {
      const result = await apiRequest<{ message: string }>(`/api/v1/admin/backups/${backup.id}/restore`, {
        method: "POST",
        body: JSON.stringify({ current_password: values.get("restore_current_password") }),
      });
      event.currentTarget.reset();
      setMessage(result.message);
    } catch (error) {
      setMessage(error instanceof Error ? error.message : "還原備份失敗");
    } finally {
      setBackupBusy(false);
    }
  }

  async function setMemberStatus(member: Member, status: "active" | "suspended") {
    const updated = await apiRequest<Member>(`/api/v1/admin/members/${member.id}`, {
      method: "PATCH",
      body: JSON.stringify({ status }),
    });
    setMembers((current) => current.map((row) => (row.id === updated.id ? updated : row)));
  }

  async function resetMemberPassword(event: FormEvent<HTMLFormElement>, member: Member) {
    event.preventDefault();
    const values = new FormData(event.currentTarget);
    try {
      await apiRequest(`/api/v1/admin/members/${member.id}/password`, {
        method: "PUT",
        body: JSON.stringify({
          current_password: values.get("owner_current_password"),
          new_password: values.get("new_password"),
        }),
      });
      setMessage(`${member.email} 的密碼已重設，該使用者需重新登入。`);
      event.currentTarget.reset();
    } catch (error) {
      setMessage(error instanceof Error ? error.message : "密碼重設失敗");
    }
  }

  async function deleteMemberAccount(event: FormEvent<HTMLFormElement>, member: Member) {
    event.preventDefault();
    const values = new FormData(event.currentTarget);
    try {
      await apiRequest(`/api/v1/admin/members/${member.id}`, {
        method: "DELETE",
        body: JSON.stringify({
          current_password: values.get("owner_current_password"),
        }),
      });
      setMembers((current) => current.filter((row) => row.id !== member.id));
      setSelectedMemberId((current) => current === member.id ? null : current);
      setMessage(`${member.email} 與所有個人資料已永久刪除。`);
    } catch (error) {
      setMessage(error instanceof Error ? error.message : "帳號刪除失敗");
    }
  }

  async function submitOpenAiKey(form: HTMLFormElement, save: boolean) {
    const values = new FormData(form);
    setKeyBusy(true);
    try {
      const path = save ? "/api/v1/admin/openai-key" : "/api/v1/admin/openai-key/test";
      const updated = await apiRequest<SharedOpenAIKeyStatus>(path, {
        method: save ? "PUT" : "POST",
        body: JSON.stringify({
          current_password: values.get("openai_current_password"),
          api_key: values.get("openai_api_key"),
        }),
      });
      if (save) {
        setOpenaiKey(updated);
        form.reset();
        setKeyMessage("OpenAI API Key 已安全儲存。");
      } else {
        setKeyMessage("OpenAI API Key 測試成功，尚未儲存。");
        await refreshOpenAiKeyStatus();
      }
    } catch (error) {
      setKeyMessage(error instanceof Error ? error.message : "OpenAI API Key 操作失敗");
    } finally {
      setKeyBusy(false);
    }
  }

  async function deleteOpenAiKey(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const values = new FormData(event.currentTarget);
    setKeyBusy(true);
    try {
      await apiRequest("/api/v1/admin/openai-key", {
        method: "DELETE",
        body: JSON.stringify({ current_password: values.get("openai_current_password") }),
      });
      setOpenaiKey(emptyOpenAIKeyStatus);
      setKeyMessage("共用 OpenAI API Key 已刪除。");
      event.currentTarget.reset();
    } catch (error) {
      setMessage(error instanceof Error ? error.message : "OpenAI API Key 刪除失敗");
    } finally {
      setKeyBusy(false);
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
        <label>
          選擇帳號
          <select value={selectedMemberId ?? ""} onChange={(event) => setSelectedMemberId(Number(event.target.value))}>
            {members.map((member) => <option key={member.id} value={member.id}>{member.email}</option>)}
          </select>
        </label>
        {(() => {
          const member = members.find((row) => row.id === selectedMemberId);
          if (member === undefined) return <p>尚無可管理帳號。</p>;
          return <>
            {member.role === "member" && <>
              <label>
                帳號狀態
                <select value={member.status} onChange={(event) => void setMemberStatus(member, event.target.value as "active" | "suspended")}>
                  <option value="active">使用中</option>
                  <option value="suspended">已停用</option>
                </select>
              </label>
              <form aria-label={`重設 ${member.email} 的密碼`} onSubmit={(event) => void resetMemberPassword(event, member)}>
                <label>新密碼<input name="new_password" type="password" minLength={8} required /></label>
                <label>目前的擁有者密碼<input name="owner_current_password" type="password" required /></label>
                <button type="submit">重設密碼</button>
              </form>
            </>}
            {member.role === "owner" && member.email === ownerEmail
              ? <p>這是目前登入的擁有者帳號，不能刪除。</p>
              : <form aria-label={`永久刪除 ${member.email}`} onSubmit={(event) => void deleteMemberAccount(event, member)}>
                <p>此操作會永久刪除帳號、履歷、職缺、GitHub 連線、分析、面試與報告資料。</p>
                <label>目前的擁有者密碼<input name="owner_current_password" type="password" required /></label>
                <button type="submit" className="danger-button">永久刪除帳號</button>
              </form>}
          </>;
        })()}
      </section>
      <section className="panel">
        <h3>登入安全</h3>
        <p>撤銷後，所有裝置都必須重新登入。</p>
        <form aria-label="撤銷所有工作階段" onSubmit={revokeSessions}>
          <label>目前的擁有者密碼<input name="current_password" type="password" required /></label>
          <button type="submit" className="danger-button">撤銷所有工作階段</button>
        </form>
      </section>
      <section className="panel">
        <h3>共用 OpenAI API Key</h3>
        {keyStatusLoading && <p>正在讀取共用 Key 狀態…</p>}
        {keyStatusError && (
          <p className="notice">無法讀取共用 Key 狀態：{keyStatusError} <button type="button" onClick={() => void refreshOpenAiKeyStatus()}>重新讀取</button></p>
        )}
        {!keyStatusLoading && !keyStatusError && <p>{openaiKey?.configured ? "已設定共用 Key" : "尚未設定共用 Key"}</p>}
        {keyMessage && <p className="notice">{keyMessage}</p>}
        {openaiKey?.key_fingerprint && <p>Key 識別：{maskedFingerprint(openaiKey.key_fingerprint)}</p>}
        {openaiKey?.updated_at && <p>上次更新：{new Date(openaiKey.updated_at).toLocaleString()}</p>}
        {openaiKey?.last_test_succeeded !== null && openaiKey?.last_test_succeeded !== undefined && (
          <p>{openaiKey.last_test_succeeded ? "最近一次測試成功" : "最近一次測試失敗"}</p>
        )}
        {openaiKey?.last_tested_at && <p>測試時間：{new Date(openaiKey.last_tested_at).toLocaleString()}</p>}
        <form aria-label="設定共用 OpenAI API Key" onSubmit={(event) => {
          event.preventDefault();
          void submitOpenAiKey(event.currentTarget, true);
        }}>
          <label>OpenAI API Key<input name="openai_api_key" type="password" autoComplete="off" required /></label>
          <label>目前密碼<input name="openai_current_password" type="password" required /></label>
          <button type="submit" disabled={keyBusy || keyStatusLoading || Boolean(keyStatusError)}>{keyBusy ? "處理中…" : "驗證並儲存"}</button>
          <button type="button" disabled={keyBusy || keyStatusLoading || Boolean(keyStatusError)} onClick={(event) => {
            const form = event.currentTarget.form;
            if (form) void submitOpenAiKey(form, false);
          }}>只測試，不儲存</button>
        </form>
        <form aria-label="刪除共用 OpenAI API Key" onSubmit={deleteOpenAiKey}>
          <label>目前密碼<input name="openai_current_password" type="password" required /></label>
          <button type="submit" className="danger-button" disabled={keyBusy || !openaiKey?.configured}>刪除共用 Key</button>
          {!openaiKey?.configured && <p>尚未儲存共用 Key，無可刪除的設定。</p>}
        </form>
      </section>
      <section className="panel">
        <h3>加密備份與安全還原</h3>
        <p>每日保留最近 7 份、每週保留最近 4 份。還原只會替換履歷、職缺、分析與面試資料；帳號、登入、API Key 與 GitHub 授權一律維持目前狀態。</p>
        <form aria-label="建立加密備份" onSubmit={(event) => void createBackup(event)}>
          <label>目前的擁有者密碼<input name="backup_current_password" type="password" required /></label>
          <button type="submit" disabled={backupBusy}>{backupBusy ? "處理中…" : "建立並驗證備份"}</button>
        </form>
        {backups.length === 0 ? <p>尚無備份。</p> : (
          <ul>
            {backups.map((backup) => <li key={backup.id}>
              {backupKindLabel(backup.kind)}備份：{new Date(backup.created_at).toLocaleString()}
              <form aria-label={`還原備份 ${backup.id}`} onSubmit={(event) => void restoreBackup(event, backup)}>
                <label>目前的擁有者密碼<input name="restore_current_password" type="password" required /></label>
                <button type="submit" className="danger-button" disabled={backupBusy}>安全還原此備份</button>
              </form>
            </li>)}
          </ul>
        )}
      </section>
    </section>
  );
}
