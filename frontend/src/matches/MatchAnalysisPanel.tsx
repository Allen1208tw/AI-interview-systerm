import { useCallback, useEffect, useMemo, useRef, useState } from "react";

import { listVersions, type DocumentVersion } from "../documents/api";
import type { RepositorySelection } from "../github/RepositoryManagementPanel";
import {
  cancelAnalysis, createMatchScope, createReport, downloadReportPdf, estimateAnalysis, getAnalysisJob, getMatchResult, getReportComparison, ignoreRepository,
  listMatchResults, preflightJob, queueAnalysis, retryRepository,
  type AnalysisEstimate, type AnalysisJob, type MatchResult, type MatchResultSummary, type Preflight, type ReportComparison, type UserReport,
} from "./api";

const stageLabels = {
  repository_reading: "讀取 repository",
  evidence_extraction: "萃取能力證據",
  job_analysis: "分析職缺需求",
  result_generation: "產生匹配結果",
  cancelled: "已取消",
} as const;

function minutes(seconds: number) { return Math.max(1, Math.ceil(seconds / 60)); }
function statusLabel(status: number) { return status === 100 ? "直接證據" : status === 50 ? "部分／相鄰證據" : "尚無證據"; }

export function MatchAnalysisPanel({ selectedJobId, repositories, embedded = false, autoStartToken = 0 }: {
  selectedJobId: number | null;
  repositories: RepositorySelection[];
  embedded?: boolean;
  autoStartToken?: number;
}) {
  const [resumes, setResumes] = useState<DocumentVersion[]>([]);
  const [jobs, setJobs] = useState<DocumentVersion[]>([]);
  const [resumeId, setResumeId] = useState<number | null>(null);
  const [jobVersionId, setJobVersionId] = useState<number | null>(null);
  const [preflight, setPreflight] = useState<Preflight | null>(null);
  const [scopeId, setScopeId] = useState<number | null>(null);
  const [estimate, setEstimate] = useState<AnalysisEstimate | null>(null);
  const [job, setJob] = useState<AnalysisJob | null>(null);
  const [results, setResults] = useState<MatchResultSummary[]>([]);
  const [detail, setDetail] = useState<MatchResult | null>(null);
  const [report, setReport] = useState<UserReport | null>(null);
  const [comparison, setComparison] = useState<ReportComparison | null>(null);
  const [message, setMessage] = useState("");
  const [busy, setBusy] = useState(false);
  const handledAutoStartToken = useRef(0);

  const refresh = useCallback(async () => {
    const [nextResumes, nextJobs, nextResults] = await Promise.all([listVersions("resume"), listVersions("job"), listMatchResults()]);
    setResumes(nextResumes.filter((item) => item.confirmed));
    setJobs(nextJobs.filter((item) => item.confirmed));
    setResumeId((current) => current ?? nextResumes.find((item) => item.confirmed)?.id ?? null);
    setJobVersionId((current) => current ?? nextJobs.find((item) => item.confirmed)?.id ?? null);
    setResults(nextResults.slice(0, 2));
  }, []);

  useEffect(() => {
    // This remote-load effect owns the resulting local UI state.
    // eslint-disable-next-line react-hooks/set-state-in-effect
    void refresh().catch((error: unknown) => setMessage(error instanceof Error ? error.message : "無法讀取匹配資料。"));
  }, [refresh]);

  useEffect(() => {
    if (job === null || !["queued", "running"].includes(job.status)) return undefined;
    const timer = window.setInterval(() => {
      void getAnalysisJob(job.id).then(setJob).catch((error: unknown) => setMessage(error instanceof Error ? error.message : "無法更新分析進度。"));
    }, 1500);
    return () => window.clearInterval(timer);
  }, [job]);

  useEffect(() => {
    if (job?.status !== "completed") return;
    // A completed worker job changes the remote result collection.
    // eslint-disable-next-line react-hooks/set-state-in-effect
    void refresh();
  }, [job?.status, refresh]);

  const repositoriesWithoutCommit = useMemo(() => repositories.filter((item) => !item.commit?.trim()), [repositories]);

  async function runPreflight() {
    if (resumeId === null || jobVersionId === null || selectedJobId === null) return;
    if (repositoriesWithoutCommit.length > 0) {
      setMessage("請為每個選取的 repository 填入特定 commit，才能建立可追溯的分析快照。");
      return;
    }
    setBusy(true); setMessage(""); setPreflight(null); setEstimate(null);
    try {
      const scope = await createMatchScope(resumeId, jobVersionId, repositories);
      setScopeId(scope.id);
      const decision = await preflightJob(scope.id, selectedJobId);
      setPreflight(decision);
      if (decision.support_status === "supported") setEstimate(await estimateAnalysis(scope.id));
    } catch (error) { setMessage(error instanceof Error ? error.message : "職缺預檢失敗。"); }
    finally { setBusy(false); }
  }

  const canPreflight = resumeId !== null && jobVersionId !== null && selectedJobId !== null && !busy;
  useEffect(() => {
    if (autoStartToken === 0 || autoStartToken === handledAutoStartToken.current || !canPreflight) return;
    handledAutoStartToken.current = autoStartToken;
    void runPreflight();
    // runPreflight intentionally reads the current selection when a user initiates analysis.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [autoStartToken, canPreflight]);

  async function start() {
    if (scopeId === null || estimate === null) return;
    setBusy(true); setMessage("");
    try { setJob(await queueAnalysis(scopeId, estimate)); }
    catch (error) { setMessage(error instanceof Error ? error.message : "無法開始分析。"); }
    finally { setBusy(false); }
  }

  async function updateJob(action: (id: number) => Promise<AnalysisJob>) {
    if (job === null) return;
    setBusy(true); setMessage("");
    try { setJob(await action(job.id)); }
    catch (error) { setMessage(error instanceof Error ? error.message : "分析操作失敗。"); }
    finally { setBusy(false); }
  }

  async function showDetail(resultId: number) {
    try { setDetail(await getMatchResult(resultId)); }
    catch (error) { setMessage(error instanceof Error ? error.message : "無法載入匹配結果。 "); }
  }

  async function makeReport(resultId: number) {
    setBusy(true); setMessage("");
    try { setReport(await createReport(resultId)); setComparison(null); }
    catch (error) { setMessage(error instanceof Error ? error.message : "無法建立報告。 "); }
    finally { setBusy(false); }
  }

  async function exportReportPdf() {
    if (report === null) return;
    setBusy(true); setMessage("");
    try { await downloadReportPdf(report.id); }
    catch (error) { setMessage(error instanceof Error ? error.message : "無法匯出 PDF 報告"); }
    finally { setBusy(false); }
  }

  async function compareReport() {
    if (report === null) return;
    setBusy(true); setMessage("");
    try {
      const nextComparison = await getReportComparison(report.id);
      setComparison(nextComparison);
      if (nextComparison.previous === null) setMessage("此履歷與職缺組合尚無前一版報告。");
    }
    catch (error) { setMessage(error instanceof Error ? error.message : "無法比較報告。"); }
    finally { setBusy(false); }
  }

  return (
    <section className={embedded ? "match-analysis embedded-match-analysis" : "panel match-analysis"} aria-labelledby="match-analysis-title">
      <h2 id="match-analysis-title">{embedded ? "開始分析" : "正式履歷匹配分析"}</h2>
      <p className="privacy-note">會依已選職缺萃取必要技術與關鍵門檻，並把已勾選的 GitHub repository 納入作品證據。私有 repository 不會顯示或送出原始碼片段。</p>
      {message && <p className="notice" role="status">{message}</p>}
      <div className="match-scope-controls">
        <label>履歷版本<select value={resumeId ?? ""} onChange={(event) => setResumeId(Number(event.target.value) || null)}><option value="">請選擇已確認履歷</option>{resumes.map((item) => <option key={item.id} value={item.id}>第 {item.version} 版</option>)}</select></label>
        <label>職缺文件版本<select value={jobVersionId ?? ""} onChange={(event) => setJobVersionId(Number(event.target.value) || null)}><option value="">請選擇已確認職缺文件</option>{jobs.map((item) => <option key={item.id} value={item.id}>第 {item.version} 版</option>)}</select></label>
      </div>
      {selectedJobId === null && <p className="field-hint">請先在「搜尋職缺」選定職缺，才能進行預檢。</p>}
      {repositories.length > 0 && <p className="field-hint">已選 {repositories.length} 個 GitHub repository 作為作品證據。</p>}
      <button type="button" disabled={!canPreflight} onClick={() => void runPreflight()}>{busy ? "處理中…" : "預檢職缺並取得預估時間"}</button>

      {preflight && preflight.support_status !== "supported" && <section className="information-issues"><h3>無法開始正式分析</h3><p>{preflight.reason ?? "此職缺不屬於 Python 軟體工程師範圍，或職缺資訊不足。"}</p></section>}
      {preflight?.support_status === "supported" && <section className="job-requirements"><h3>職缺必要技術與關鍵門檻</h3><h4>必要技術</h4><ul>{preflight.requirements.map((item, index) => <li key={`${item.requirement ?? item.name ?? "requirement"}-${index}`}>{item.requirement ?? item.name}</li>)}</ul><h4>關鍵門檻</h4><ul>{preflight.critical_thresholds.map((item, index) => <li key={`${item.requirement ?? item.name ?? "threshold"}-${index}`}>{item.requirement ?? item.name}</li>)}</ul></section>}
      {preflight?.support_status === "supported" && estimate && !job && <section className="match-confirmation"><h3>確認正式分析</h3><p>職缺預檢通過。預估時間：約 {minutes(estimate.min_seconds)}–{minutes(estimate.max_seconds)} 分鐘。</p><p className="field-hint">按下開始後會建立可追溯快照；分析完成前可取消。</p><button type="button" disabled={busy} onClick={() => void start()}>開始分析</button></section>}
      {job && <section className="match-progress" aria-live="polite"><h3>分析進度</h3><ol>{Object.entries(stageLabels).filter(([stage]) => stage !== "cancelled").map(([stage, label]) => <li key={stage} className={job.stage === stage ? "active-stage" : ""}>{label}{job.stage === stage && "（進行中）"}</li>)}</ol><p>目前狀態：{job.status === "paused" ? "已暫停" : stageLabels[job.stage]}</p>{job.status === "paused" && <div className="repository-failure"><p>無法讀取 {job.failed_repository}：{job.failure_message ?? "暫時無法讀取"}</p><button type="button" disabled={busy} onClick={() => void updateJob(retryRepository)}>再試一次</button><button type="button" disabled={busy} onClick={() => void updateJob(ignoreRepository)}>忽略此 repository 並繼續</button><button type="button" className="danger-button" disabled={busy} onClick={() => void updateJob(cancelAnalysis)}>取消分析</button></div>}{["queued", "running"].includes(job.status) && <button type="button" className="danger-button" disabled={busy} onClick={() => void updateJob(cancelAnalysis)}>取消分析</button>}{job.partial_analysis && <p className="notice">部分 repository 已排除，仍會顯示正式總分：{job.excluded_repositories.join("、")}</p>}{job.status === "cancelled" && <p className="notice">分析已取消，未產生結果。</p>}</section>}

      {results.length > 0 && <section className="match-results"><h3>匹配結果</h3>{results.map((result, index) => <article className="match-result-summary" key={result.id}><p className="eyebrow">{index === 0 ? "最新結果" : "前一版本"} · 第 {result.version} 版</p><h4>{result.total_score} 分 · {result.conclusion}</h4>{result.partial_analysis && <p className="notice">部分分析，已排除：{result.excluded_repositories.join("、")}</p>}{result.github_disconnected && <p className="notice">GitHub 已解除連結；此結果保留既有證據摘要。</p>}<dl className="score-breakdown"><div><dt>Python 核心</dt><dd>{result.python_core_score} / 30</dd></div><div><dt>必要技術</dt><dd>{result.required_technology_score} / 45</dd></div><div><dt>實務經驗與成果</dt><dd>{result.practical_experience_score} / 25</dd></div></dl><p>{result.summary}</p><button type="button" className="text-button" onClick={() => void showDetail(result.id)}>展開能力與來源證據</button><button type="button" className="text-button" disabled={busy} onClick={() => void makeReport(result.id)}>建立固定報告</button></article>)}</section>}
      {report && <section className="match-result-detail" aria-live="polite"><h3>分析報告</h3><button type="button" disabled={busy} onClick={() => void exportReportPdf()}>下載繁體中文 PDF</button><p>規則版本：{report.rule_version}；建立時間：{new Date(report.created_at).toLocaleString("zh-TW")}</p><h4>固定來源</h4><p>履歷第 {report.snapshot.sources.resume.version ?? "未保留"} 版；職缺「{report.snapshot.sources.job.title}」第 {report.snapshot.sources.job.version ?? "未保留"} 版。</p><p>GitHub repository：{report.snapshot.sources.github_repositories.length ? report.snapshot.sources.github_repositories.map((item) => item.repository).join("、") : "未納入"}</p><h4>分析結果</h4><p>{report.snapshot.analysis.scores.total} 分 · {report.snapshot.analysis.conclusion}；{report.snapshot.analysis.summary}</p><h4>關鍵門檻</h4><ul>{report.snapshot.analysis.critical_requirements.map((item) => <li key={item.requirement}>{item.requirement}：{statusLabel(item.status)}</li>)}</ul><h4>改善方向</h4><ul>{report.snapshot.analysis.suggestions.map((item) => <li key={item}>{item}</li>)}</ul>{report.snapshot.interview && <><h4>模擬面試</h4><p>題目涵蓋率 {report.snapshot.interview.coverage}%；回答深度 {report.snapshot.interview.answer_depth} 分。</p></>}<h4>報告限制</h4><ul>{report.snapshot.limitations.map((item) => <li key={item}>{item}</li>)}</ul></section>}
      {report && <section className="match-result-detail"><button type="button" className="text-button" disabled={busy} onClick={() => void compareReport()}>與前一版比較</button>{comparison?.previous && <><h3>最新與前一版比較</h3><p>最新報告 {comparison.current.summary.total_score} 分；前一版 {comparison.previous.summary.total_score} 分。</p><h4>分數變化</h4><ul>{Object.entries(comparison.changes.scores).map(([name, change]) => <li key={name}>{name}：{change.previous ?? "未保留"} → {change.current ?? "未保留"}{change.delta === null ? "" : `（${change.delta >= 0 ? "+" : ""}${change.delta}）`}</li>)}</ul><h4>關鍵門檻變化</h4>{comparison.changes.critical_requirements.length ? <ul>{comparison.changes.critical_requirements.map((item) => <li key={item.name}>{item.name}：{item.previous === null ? "前一版未列出" : statusLabel(item.previous)} → {item.current === null ? "最新版未列出" : statusLabel(item.current)}</li>)}</ul> : <p>關鍵門檻沒有變化。</p>}<h4>證據變化</h4>{comparison.changes.evidence.length ? <ul>{comparison.changes.evidence.map((item) => <li key={item.name}>{item.name}：{item.previous === null ? "前一版未列出" : statusLabel(item.previous)} → {item.current === null ? "最新版未列出" : statusLabel(item.current)}</li>)}</ul> : <p>來源證據沒有變化。</p>}<h4>模擬面試變化</h4><ul>{Object.entries(comparison.changes.interview).map(([name, change]) => <li key={name}>{name}：{change.previous ?? "未保留"} → {change.current ?? "未保留"}{change.delta === null ? "" : `（${change.delta >= 0 ? "+" : ""}${change.delta}）`}</li>)}</ul></>}</section>}
      {detail && <section className="match-result-detail"><h3>能力與來源證據</h3><button type="button" className="text-button" onClick={() => setDetail(null)}>收合明細</button><h4>關鍵門檻</h4><ul>{detail.critical_requirements.map((item) => <li key={item.requirement}><strong>{item.requirement}</strong>：{statusLabel(item.status)}{item.job_excerpt && `；職缺依據：${item.job_excerpt}`}</li>)}</ul><h4>改善建議</h4><ul>{detail.suggestions.slice(0, 3).map((item) => <li key={item}>{item}</li>)}</ul><h4>能力證據</h4><ul>{detail.evidence.map((item, index) => <li key={`${item.capability}-${index}`}><strong>{item.capability}</strong>：{statusLabel(item.status)}<br />{item.source_kind} · {item.source_reference}<br />{item.summary}</li>)}</ul></section>}
    </section>
  );
}
