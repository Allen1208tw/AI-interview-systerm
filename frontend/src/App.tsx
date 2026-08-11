import { useEffect, useState } from "react";

import { AdminPanel } from "./admin/AdminPanel";
import { AuthPanel } from "./auth/AuthPanel";
import type { Account } from "./auth/api";
import { fetchSystemHealth } from "./health/api";
import type { SystemHealth } from "./health/types";
import { DocumentsPanel } from "./documents/DocumentsPanel";
import { JobsPanel } from "./jobs/JobsPanel";
import {
  GitHubInstallationCallback,
  RepositoryManagementPanel,
} from "./github/RepositoryManagementPanel";
import type { RepositorySelection } from "./github/RepositoryManagementPanel";
import "./styles.css";

const labels = {
  database: "資料庫",
  redis: "即時服務",
  worker: "背景工作",
  configuration: "系統設定",
} as const;

export default function App() {
  const [health, setHealth] = useState<SystemHealth | null>(null);
  const [failed, setFailed] = useState(false);
  const [account, setAccount] = useState<Account | null>(null);
  const [repositorySelections, setRepositorySelections] = useState<RepositorySelection[]>([]);

  useEffect(() => {
    const controller = new AbortController();
    fetchSystemHealth(controller.signal).then(setHealth).catch((error: unknown) => {
      if (!(error instanceof DOMException && error.name === "AbortError")) {
        setFailed(true);
      }
    });
    return () => controller.abort();
  }, []);

  async function logout() {
    await fetch("/api/v1/auth/logout", { method: "POST", credentials: "include" });
    setAccount(null);
  }

  return (
    <main className="app-shell">
      <GitHubInstallationCallback />
      <h1>AI 履歷分析與模擬面試系統</h1>
      {failed && <p className="summary error">無法連線到伺服器</p>}
      {!failed && !health && <p className="summary">正在檢查系統狀態</p>}
      {health && (
        <p className={`summary ${health.status === "ok" ? "success" : "error"}`}>
          {health.status === "ok" ? "系統可以使用" : "部分服務暫時無法使用"}
        </p>
      )}
      <ul>
        {health?.components.map((item) => (
          <li key={item.name} className={item.status === "ok" ? "success" : "error"}>
            {labels[item.name]}：{item.status === "ok" ? "正常" : "異常"}
          </li>
        ))}
      </ul>
      {account === null && <AuthPanel onAuthenticated={setAccount} />}
      {account !== null && (
        <div className="session-bar">
          <span>{account.email}</span>
          <button type="button" onClick={() => void logout()}>登出</button>
        </div>
      )}
      {account?.role === "owner" && (
        <AdminPanel ownerEmail={account.email} onSessionRevoked={() => setAccount(null)} />
      )}
      {account?.role === "member" && (
        <>
          <section className="panel">
            <h2>歡迎回來</h2>
            <p>{account.email}</p>
          </section>
          <DocumentsPanel />
          <RepositoryManagementPanel onRepositorySelectionsChange={setRepositorySelections} />
          <JobsPanel repositories={repositorySelections} />
        </>
      )}
    </main>
  );
}
