import { useCallback, useEffect, useRef, useState } from "react";

import { CodingTaskPanel } from "../code/CodingTaskPanel";
import {
  answerInterview,
  completeCodingTask,
  getInterview,
  startInterview,
  transitionInterview,
  type Interview,
} from "./api";

type Props = {
  selectedJobId: number;
  resumeVersionId: number;
  repositories: string[];
  onFinished?: (interview: Interview) => void;
};

const targets = { 15: 70, 30: 80, 45: 90 } as const;
const minimumQuestionCounts = { 15: 3, 30: 7, 45: 10 } as const;

function formatRemainingTime(seconds: number) {
  const safeSeconds = Math.max(0, seconds);
  const minutes = Math.floor(safeSeconds / 60).toString().padStart(2, "0");
  const remainder = (safeSeconds % 60).toString().padStart(2, "0");
  return `${minutes}:${remainder}`;
}

function InterviewTimer({
  interviewId,
  status,
  remainingSeconds,
  paused,
  onExpired,
}: {
  interviewId: number;
  status: Interview["status"];
  remainingSeconds: number;
  paused: boolean;
  onExpired: (interviewId: number) => void;
}) {
  const [displayRemainingSeconds, setDisplayRemainingSeconds] = useState(remainingSeconds);

  useEffect(() => {
    if (status !== "active" || paused) return undefined;

    const deadline = Date.now() + (remainingSeconds * 1_000);
    const interval = window.setInterval(() => {
      setDisplayRemainingSeconds(Math.max(0, Math.ceil((deadline - Date.now()) / 1_000)));
    }, 1_000);
    return () => window.clearInterval(interval);
  }, [paused, remainingSeconds, status]);

  useEffect(() => {
    if (status === "active" && displayRemainingSeconds === 0) onExpired(interviewId);
  }, [displayRemainingSeconds, interviewId, onExpired, status]);

  return (
    <div className={`interview-timer${displayRemainingSeconds <= 60 ? " is-urgent" : ""}`} aria-live="polite">
      <span>剩餘時間</span>
      <strong>{formatRemainingTime(displayRemainingSeconds)}</strong>
    </div>
  );
}

export function InterviewPanel({ selectedJobId, resumeVersionId, repositories, onFinished }: Props) {
  const [duration, setDuration] = useState<15 | 30 | 45>(15);
  const [interview, setInterview] = useState<Interview | null>(null);
  const [answer, setAnswer] = useState("");
  const [message, setMessage] = useState("");
  const [isPreparingQuestion, setIsPreparingQuestion] = useState(false);
  const socket = useRef<WebSocket | null>(null);
  const expirySyncInterviewId = useRef<number | null>(null);
  const reportedInterviewId = useRef<number | null>(null);

  useEffect(() => {
    expirySyncInterviewId.current = null;
    reportedInterviewId.current = null;
  }, [interview?.id]);

  useEffect(() => {
    if (!interview || (interview.status !== "completed" && interview.status !== "expired")) return;
    if (reportedInterviewId.current === interview.id) return;
    reportedInterviewId.current = interview.id;
    onFinished?.(interview);
  }, [interview, onFinished]);

  const synchronizeExpiredInterview = useCallback((interviewId: number) => {
    if (expirySyncInterviewId.current === interviewId) return;
    expirySyncInterviewId.current = interviewId;
    void getInterview(interviewId)
      .then((updatedInterview) => setInterview(updatedInterview))
      .catch((error: unknown) => setMessage(error instanceof Error ? error.message : "Unable to synchronize the interview status."));
  }, []);

  useEffect(() => {
    if (interview?.status !== "active" || typeof WebSocket === "undefined") return undefined;
    const protocol = location.protocol === "https:" ? "wss" : "ws";
    const connection = new WebSocket(`${protocol}://${location.host}/api/v1/interviews/${interview.id}/ws`);
    socket.current = connection;
    connection.onmessage = (event) => {
      const data = JSON.parse(String(event.data)) as Interview;
      if (data.id === interview.id) setInterview(data);
    };
    connection.onerror = () => setMessage("即時連線暫時中斷，仍可重試或恢復面試。");
    return () => connection.close();
  }, [interview?.id, interview?.status]);

  async function run(operation: () => Promise<Interview>) {
    setMessage("");
    try {
      setInterview(await operation());
    } catch (error) {
      setMessage(error instanceof Error ? error.message : "面試操作失敗");
    }
  }

  async function submitAnswer() {
    if (interview === null || !answer.trim()) return;
    setIsPreparingQuestion(true);
    setMessage("正在根據回答準備下一題…");
    try {
      const next = await answerInterview(interview.id, answer);
      setAnswer("");
      setInterview(next);
      setMessage("");
    } catch (error) {
      setMessage(error instanceof Error ? error.message : "面試操作失敗");
    } finally {
      setIsPreparingQuestion(false);
    }
  }

  if (interview === null) {
    return (
      <section className="analysis-panel" aria-label="模擬面試">
        <h3>模擬面試</h3>
        <p>固定使用目前職缺、履歷與 GitHub 專案。未評估能力不算零分。</p>
        <label>
          面試時長
          <select value={duration} onChange={(event) => setDuration(Number(event.target.value) as 15 | 30 | 45)}>
            <option value={15}>15 分鐘（至少 3 題；目標覆蓋 70%）</option>
            <option value={30}>30 分鐘（至少 7 題；目標覆蓋 80%）</option>
            <option value={45}>45 分鐘（至少 10 題；目標覆蓋 90%）</option>
          </select>
        </label>
        <p>本次至少 {minimumQuestionCounts[duration]} 題，目標覆蓋：{targets[duration]}%；GitHub 來源：{repositories.join("、") || "未選擇"}。</p>
        <p>關鍵門檻：每項已測的必要技術至少達到 2/4；未達標時會限制模擬分級。</p>
        <button type="button" onClick={() => void run(() => startInterview(selectedJobId, resumeVersionId, duration, repositories))}>開始模擬面試</button>
        {message && <p role="status" className="notice">{message}</p>}
      </section>
    );
  }

  const hasFinished = interview.status === "completed" || interview.status === "expired";

  return (
    <section className="analysis-panel" aria-label="進行中的模擬面試">
      <h3>模擬面試</h3>
      <p>狀態：{interview.status}；能力覆蓋：{interview.coverage}%／目標 {interview.coverage_target}%</p>
      <InterviewTimer
        key={`${interview.id}-${interview.status}-${interview.remaining_seconds}`}
        interviewId={interview.id}
        status={interview.status}
        remainingSeconds={interview.remaining_seconds}
        paused={isPreparingQuestion}
        onExpired={synchronizeExpiredInterview}
      />
      {interview.current_question && interview.source_snapshot.coding_stage !== "active" && <>
        <p><strong>問題：</strong>{interview.current_question}</p>
        <textarea
          aria-label="面試回答"
          className="interview-answer"
          rows={10}
          value={answer}
          onChange={(event) => setAnswer(event.target.value)}
        />
        <button type="button" disabled={!answer.trim() || isPreparingQuestion} onClick={() => void submitAnswer()}>
          {isPreparingQuestion ? "正在準備下一題…" : "送出回答"}
        </button>
      </>}
      {interview.status === "active" && interview.source_snapshot.coding_stage === "active" && interview.source_snapshot.coding_task && (
        <CodingTaskPanel
          task={interview.source_snapshot.coding_task}
          onComplete={(result) => void run(() => completeCodingTask(interview.id, interview.source_snapshot.coding_task!.id, result))}
        />
      )}
      {interview.status === "active" && <button type="button" onClick={() => void run(() => transitionInterview(interview.id, "pause"))}>暫停面試</button>}
      {interview.status === "paused" && <button type="button" onClick={() => void run(() => transitionInterview(interview.id, "resume"))}>繼續面試</button>}
      {interview.status === "processing_failed" && <>
        <p className="notice">{interview.failure_message ?? "面試處理暫時失敗。"}</p>
        <button type="button" onClick={() => void run(() => transitionInterview(interview.id, "retry"))}>再試一次</button>
      </>}
      {!hasFinished && <button type="button" onClick={() => void run(() => transitionInterview(interview.id, "finish"))}>結束並查看結果</button>}
      {hasFinished && <>
        {interview.status === "expired" && <p className="notice">時間已到，以下是本次已完成題目的結果。</p>}
        <InterviewResult interview={interview} />
        {interview.source_snapshot.coding_result && <section className="code-result" aria-label="Coding task result">
          <h4>Coding task result</h4>
          <p>Status: {interview.source_snapshot.coding_result.status}</p>
          {interview.source_snapshot.coding_result.test_summary && <p>Tests passed: {interview.source_snapshot.coding_result.test_summary.passed} / {interview.source_snapshot.coding_result.test_summary.total}</p>}
          <p>This result shows how your submitted solution handled the task checks.</p>
        </section>}
        <button type="button" onClick={() => {
          socket.current?.close();
          setAnswer("");
          setMessage("");
          setInterview(null);
        }}>重新進行模擬面試</button>
      </>}
      {message && <p role="status" className="notice">{message}</p>}
    </section>
  );
}

function InterviewResult({ interview }: { interview: Interview }) {
  return <>
    <p>面試準備度：{interview.interview_readiness}；綜合分數：{interview.composite_score}；{interview.grade}</p>
    <p>關鍵門檻：{interview.critical_threshold_met ? "已達標" : "未達標"}</p>
    <p>未評估能力：{interview.unevaluated_capabilities.join("、") || "無"}</p>
    <ul>{interview.evidence_cards.map((card, index) => (
      <li key={`${card.capability}-${index}`}>
        <strong>{card.capability}</strong>：{card.score}/4，{card.rationale}
        <details><summary>查看評分證據</summary><p>問題：{card.question}</p><p>回答：{card.answer_excerpt}</p><p>信心：{card.confidence}</p></details>
      </li>
    ))}</ul>
  </>;
}
