import { useEffect, useState } from "react";

import { runCode, type CodeExecution } from "./api";

export type CodingTask = {
  id: string;
  title: string;
  focus: string;
  prompt: string;
  starter_code: string;
};

const QUESTION_DURATION_SECONDS = 5 * 60;
const WARNING_AT_SECONDS = 60;

function formatRemainingTime(seconds: number) {
  return `${Math.floor(seconds / 60).toString().padStart(2, "0")}:${(seconds % 60).toString().padStart(2, "0")}`;
}

export function CodingTaskPanel({
  task,
  onComplete,
}: {
  task: CodingTask;
  onComplete?: (result: CodeExecution) => void;
}) {
  const [source, setSource] = useState(task.starter_code);
  const [result, setResult] = useState<CodeExecution | null>(null);
  const [message, setMessage] = useState("");
  const [running, setRunning] = useState(false);
  const [remainingSeconds, setRemainingSeconds] = useState(QUESTION_DURATION_SECONDS);
  const [finalExecutionUsed, setFinalExecutionUsed] = useState(false);

  useEffect(() => {
    if (remainingSeconds === 0) return undefined;
    const timer = window.setInterval(() => {
      setRemainingSeconds((current) => Math.max(0, current - 1));
    }, 1_000);
    return () => window.clearInterval(timer);
  }, [remainingSeconds]);

  const finalExecutionAvailable = remainingSeconds === 0 && !finalExecutionUsed;

  async function execute() {
    if (remainingSeconds === 0 && !finalExecutionAvailable) return;
    setRunning(true);
    setMessage("");
    try {
      setResult(await runCode(source, task.id));
    } catch (error) {
      setMessage(error instanceof Error ? error.message : "程式執行失敗。請再試一次。");
    } finally {
      setRunning(false);
      if (remainingSeconds === 0) setFinalExecutionUsed(true);
    }
  }

  return (
    <section className="coding-task" aria-label="程式實作題">
      <h4>{task.title}</h4>
      <p><strong>技術情境：</strong>{task.focus}</p>
      <p>{task.prompt}</p>
      <div className={`coding-timer${remainingSeconds <= WARNING_AT_SECONDS ? " is-urgent" : ""}`} aria-live="polite">
        <span>程式題剩餘時間</span>
        <strong>{formatRemainingTime(remainingSeconds)}</strong>
      </div>
      {remainingSeconds <= WARNING_AT_SECONDS && remainingSeconds > 0 && <p className="notice">剩下一分鐘，請準備完成作答。</p>}
      {remainingSeconds === 0 && <p className="notice">作答時間結束；你仍可修改程式並進行最後一次執行。</p>}
      <label>
        程式碼
        <textarea
          className="coding-source"
          aria-label="程式碼"
          rows={14}
          value={source}
          onChange={(event) => setSource(event.target.value)}
        />
      </label>
      <button type="button" disabled={running || !source.trim() || (remainingSeconds === 0 && !finalExecutionAvailable)} onClick={() => void execute()}>
        {running ? "正在隔離環境執行…" : remainingSeconds === 0 ? "最後一次執行" : "Run code"}
      </button>
      {onComplete && result && (
        <button type="button" onClick={() => onComplete(result)}>
          Complete coding task and view interview result
        </button>
      )}
      {message && <p className="notice" role="status">{message}</p>}
      {result && <section className="code-result" aria-label="程式執行結果">
        <p><strong>{result.status}</strong></p>
        {result.reason && <p className="notice">{result.reason}</p>}
        {result.test_summary && <p>測資結果：{result.test_summary.passed} / {result.test_summary.total} 通過</p>}
        {result.test_cases && <ul className="test-case-results">
          {result.test_cases.map((testCase) => (
            <li key={`${testCase.kind}-${testCase.name}`} className={testCase.passed ? "passed" : "failed"}>
              {testCase.kind === "hidden" ? "隱藏測資" : testCase.kind === "edge" ? "邊界案例" : "公開測資"}：
              {testCase.name} — {testCase.passed ? "通過" : "未通過"}
              {testCase.error && `（${testCase.error}）`}
            </li>
          ))}
        </ul>}
        {result.stdout && <pre>{result.stdout}</pre>}
        {result.stderr && <pre className="error">{result.stderr}</pre>}
      </section>}
    </section>
  );
}
