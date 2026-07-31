import { useEffect, useState } from "react";

import { fetchSystemHealth } from "./health/api";
import type { SystemHealth } from "./health/types";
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

  useEffect(() => {
    const controller = new AbortController();
    fetchSystemHealth(controller.signal).then(setHealth).catch((error: unknown) => {
      if (!(error instanceof DOMException && error.name === "AbortError")) {
        setFailed(true);
      }
    });
    return () => controller.abort();
  }, []);

  return (
    <main>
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
    </main>
  );
}
