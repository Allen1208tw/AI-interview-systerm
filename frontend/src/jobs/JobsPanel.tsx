import { useEffect, useMemo, useRef, useState } from "react";

import { listVersions } from "../documents/api";
import type { RepositorySelection } from "../github/RepositoryManagementPanel";
import { InterviewPanel } from "../interviews/InterviewPanel";
import {
  analyseJob,
  downloadAnalysisReportPdf,
  getAnalysisReportOptions,
  importJob,
  InformationIssuesError,
  loadJobDetails,
  searchJobs,
  selectJob,
  type InformationIssue,
  type JobInformationSufficiency,
  type JobAnalysis,
  type AnalysisReportOptions,
  type JobListing,
  type SourceHealth,
} from "./api";

const TAIWAN_LOCATIONS = [
  "台北市", "新北市", "桃園市", "台中市", "台南市", "高雄市", "新竹市", "新竹縣",
  "基隆市", "宜蘭縣", "花蓮縣", "台東縣", "苗栗縣", "彰化縣", "南投縣", "雲林縣",
  "嘉義市", "嘉義縣", "屏東縣", "澎湖縣", "金門縣", "連江縣",
];

type SortKey = "title" | "location" | "experience" | "salary" | "company";
const PAGE_SIZE = 10;
const jobKey = (job: JobListing) => `${job.source}:${job.external_id}`;

const selectedJobMissingIssue: InformationIssue = {
  code: "selected_job_missing",
  severity: "blocking",
  status: "blocking",
  message: "尚未選定職缺。",
  impact: "缺少職缺內容，無法判斷匹配情況。",
  source: "job",
  remedy: "請從搜尋結果選定職缺，或使用手動匯入入口。",
  evidence: [],
};

const resumeVersionMissingIssue: InformationIssue = {
  code: "resume_version_missing",
  severity: "blocking",
  status: "blocking",
  message: "尚未選擇可分析的履歷版本。",
  impact: "缺少履歷內容，無法進行職缺匹配分析。",
  source: "resume",
  remedy: "請先上傳或選擇一份履歷版本。",
  evidence: [],
};

export function JobsPanel({ repositories = [] }: { repositories?: RepositorySelection[] }) {
  const [keyword, setKeyword] = useState("");
  const [locations, setLocations] = useState<string[]>([]);
  const [results, setResults] = useState<JobListing[]>([]);
  const [localFilter, setLocalFilter] = useState("");
  const [message, setMessage] = useState("");
  const [busy, setBusy] = useState(false);
  const [isAnalysing, setIsAnalysing] = useState(false);
  const [selected, setSelected] = useState<string | null>(null);
  const [selectedJobId, setSelectedJobId] = useState<number | null>(null);
  const [analysis, setAnalysis] = useState<JobAnalysis | null>(null);
  const [reportOptions, setReportOptions] = useState<AnalysisReportOptions | null>(null);
  const [reportAnalysisId, setReportAnalysisId] = useState<number | null>(null);
  const [reportInterviewId, setReportInterviewId] = useState<number | null>(null);
  const [informationIssues, setInformationIssues] = useState<InformationIssue[]>([]);
  const [sourceHealth, setSourceHealth] = useState<SourceHealth[]>([]);
  const [selectedSufficiency, setSelectedSufficiency] = useState<JobInformationSufficiency | null>(null);
  const [pastedTitle, setPastedTitle] = useState("");
  const [pastedUrl, setPastedUrl] = useState("");
  const [pastedContent, setPastedContent] = useState("");
  const [sortKey, setSortKey] = useState<SortKey>("title");
  const [sortDirection, setSortDirection] = useState<"asc" | "desc">("asc");
  const [currentPage, setCurrentPage] = useState(1);
  const [hasResumeVersion, setHasResumeVersion] = useState(false);
  const [resumeVersionId, setResumeVersionId] = useState<number | null>(null);
  const [detailStatus, setDetailStatus] = useState<Record<string, "loading" | "loaded" | "failed">>({});
  const requestedDetails = useRef(new Set<string>());
  const detailGeneration = useRef(0);

  useEffect(() => {
    void listVersions("resume").then((versions) => {
      setHasResumeVersion(versions.length > 0);
      setResumeVersionId(versions[0]?.id ?? null);
    });
  }, []);

  async function submit() {
    detailGeneration.current += 1;
    setBusy(true);
    setMessage("正在搜尋 1111 職缺資料；完整搜尋可能需要幾分鐘，請勿關閉此頁面。");
    setAnalysis(null);
    try {
      const search = await searchJobs(keyword, locations);
      requestedDetails.current.clear();
      setDetailStatus({});
      setResults(search.results);
      setInformationIssues(search.information_issues ?? []);
      setSourceHealth(search.source_health ?? []);
      const unavailable = Object.entries(search.source_status)
        .filter(([, status]) => status !== "ok")
        .map(([source, status]) => `${source}：${status === "blocked"
          ? "已被驗證機制阻擋，未嘗試繞過"
          : status === "partially_blocked"
            ? "部分頁面受驗證機制阻擋，結果可能不完整"
            : "暫時無法使用"}`);
      if (unavailable.length > 0) setMessage(unavailable.join("；"));
      if (search.results.length === 0) {
        const emptyMessage = "沒有符合 Python／AI 工程職類的職缺；請調整關鍵字或工作地點後重試。";
        setMessage((current) => current ? `${current}；${emptyMessage}` : emptyMessage);
      }
      setCurrentPage(1);
      setLocalFilter("");
      setSelected(null);
      setSelectedJobId(null);
      setSelectedSufficiency(null);
    } catch (error) {
      setInformationIssues([]);
      setSourceHealth([]);
      setMessage(error instanceof Error ? error.message : "職缺搜尋失敗");
    } finally {
      setBusy(false);
    }
  }

  function changeSort(nextKey: SortKey) {
    if (sortKey === nextKey) {
      setSortDirection((current) => current === "asc" ? "desc" : "asc");
    } else {
      setSortKey(nextKey);
      setSortDirection("asc");
    }
    setCurrentPage(1);
  }

  const filteredResults = useMemo(() => {
    const filter = localFilter.trim().toLocaleLowerCase();
    if (!filter) return results;
    return results.filter((item) => [item.title, item.company, item.location, item.experience, item.salary]
      .join(" ").toLocaleLowerCase().includes(filter));
  }, [localFilter, results]);
  const sortedResults = useMemo(() => [...filteredResults].sort((left, right) => {
    const comparison = left[sortKey].localeCompare(right[sortKey], "zh-Hant");
    return sortDirection === "asc" ? comparison : -comparison;
  }), [filteredResults, sortDirection, sortKey]);
  const pageCount = Math.max(1, Math.ceil(sortedResults.length / PAGE_SIZE));
  const visibleResults = useMemo(
    () => sortedResults.slice((currentPage - 1) * PAGE_SIZE, currentPage * PAGE_SIZE),
    [currentPage, sortedResults],
  );
  const sortIndicator = (key: SortKey) => sortKey === key ? (sortDirection === "asc" ? " ↑" : " ↓") : "";
  const resumeLanguageEvidence = analysis?.language_evidence
    .filter((item) => !item.startsWith("職缺原文："))
    .map((item) => item.replace(/^履歷原文：/, "")) ?? [];
  const preAnalysisIssues = useMemo(() => {
    if (results.length === 0) return [];
    if (selectedJobId === null) return [selectedJobMissingIssue];
    return hasResumeVersion ? [] : [resumeVersionMissingIssue];
  }, [hasResumeVersion, results.length, selectedJobId]);
  const displayedInformationIssues = [
    ...informationIssues,
    ...(selectedSufficiency?.issues ?? []),
    ...preAnalysisIssues.filter((issue) => (
      !informationIssues.some((current) => current.code === issue.code)
    )),
  ];
  useEffect(() => {
    const pending = visibleResults.filter((job) => (
      job.source === "1111" && !requestedDetails.current.has(jobKey(job))
    ));
    if (pending.length === 0) return;
    const generation = detailGeneration.current;
    for (const job of pending) requestedDetails.current.add(jobKey(job));
    setDetailStatus((current) => ({
      ...current,
      ...Object.fromEntries(pending.map((job) => [jobKey(job), "loading"])),
    }));
    void loadJobDetails(pending).then((details) => {
      if (generation !== detailGeneration.current) return;
      const detailByKey = new Map(details.map((job) => [jobKey(job), job]));
      setResults((current) => current.map((job) => {
        const detailed = detailByKey.get(jobKey(job));
        return detailed?.applicant_count_kind === "detail_exact" ? detailed : job;
      }));
      setDetailStatus((current) => ({
        ...current,
        ...Object.fromEntries(pending.map((job) => {
          const detailed = detailByKey.get(jobKey(job));
          return [
            jobKey(job),
            detailed?.applicant_count_kind === "detail_exact" ? "loaded" : "failed",
          ];
        })),
      }));
    }).catch(() => {
      if (generation !== detailGeneration.current) return;
      setDetailStatus((current) => ({
        ...current,
        ...Object.fromEntries(pending.map((job) => [jobKey(job), "failed"])),
      }));
    });
  }, [visibleResults]);

  async function importPasted() {
    setBusy(true);
    setMessage("");
    try {
      const imported = await importJob({ title: pastedTitle, url: pastedUrl, content: pastedContent });
      const chosen = await selectJob(imported);
      setResults((current) => [chosen, ...current]);
      setSelected(chosen.external_id);
      setSelectedJobId(chosen.id ?? null);
      setInformationIssues([]);
      setSelectedSufficiency(chosen.information_sufficiency ?? null);
      setPastedTitle("");
      setPastedUrl("");
      setPastedContent("");
    } catch (error) {
      setMessage(error instanceof Error ? error.message : "職缺匯入失敗");
    } finally {
      setBusy(false);
    }
  }

  async function chooseJob(job: JobListing) {
    setBusy(true);
    setMessage("");
    try {
      const chosen = await selectJob(job);
      setSelected(job.external_id);
      setSelectedJobId(chosen.id ?? null);
      setInformationIssues([]);
      setSelectedSufficiency(chosen.information_sufficiency ?? null);
      setResults((current) => current.map((item) => (
        item.source === job.source && item.external_id === job.external_id ? chosen : item
      )));
      setHasResumeVersion((await listVersions("resume")).length > 0);
    } catch (error) {
      setMessage(error instanceof Error ? error.message : "職缺選定失敗");
    } finally {
      setBusy(false);
    }
  }

  async function analyseSelected() {
    await runAnalysis(selectedJobId);
  }

  async function runAnalysis(jobId: number | null) {
    if (jobId === null) return;
    setBusy(true);
    setIsAnalysing(true);
    setMessage("");
    try {
      const versions = await listVersions("resume");
      if (versions.length === 0) throw new Error("請先上傳履歷");
      setResumeVersionId(versions[0].id);
      const result = await analyseJob(jobId, versions[0].id, repositories);
      setAnalysis(result);
      const options = await getAnalysisReportOptions(jobId);
      setReportOptions(options);
      setReportAnalysisId(result.id ?? null);
      setReportInterviewId(null);
      setInformationIssues(result.information_issues ?? []);
    } catch (error) {
      if (error instanceof InformationIssuesError) setInformationIssues(error.informationIssues);
      setMessage(error instanceof Error ? error.message : "履歷分析失敗");
    } finally {
      setIsAnalysing(false);
      setBusy(false);
    }
  }

  return (
    <section className="panel">
      <h2>搜尋職缺</h2>
      <label>
        職缺關鍵字
        <input value={keyword} placeholder="例如：Python 後端工程師" onChange={(event) => setKeyword(event.target.value)} />
      </label>
      <fieldset className="location-picker">
        <legend>工作地點</legend>
        <span className="field-hint">請直接勾選想搜尋的縣市；不勾選代表搜尋全部縣市。</span>
        <span className="location-grid" role="group" aria-label="工作地點（可複選）">
          {TAIWAN_LOCATIONS.map((location) => (
            <label className="checkbox location-option" key={location}>
              <input
                type="checkbox"
                value={location}
                checked={locations.includes(location)}
                onChange={(event) => setLocations((current) => event.target.checked
                  ? [...current, location]
                  : current.filter((item) => item !== location))}
              />
              <span>{location}</span>
            </label>
          ))}
        </span>
      </fieldset>
      <button type="button" disabled={busy || !keyword.trim()} onClick={() => void submit()}>
        {busy ? "搜尋中，請稍候…" : "搜尋職缺"}
      </button>
      {message && <p className="notice" role="status">{message}</p>}
      {sourceHealth.length > 0 && (
        <section className="source-health" aria-label="職缺來源狀態">
          <h3>職缺來源狀態</h3>
          <ul>
            {sourceHealth.map((item) => (
              <li key={item.source}>
                <strong>{item.source}</strong>：{item.message}
                {item.remedy && <p>建議：{item.remedy}</p>}
              </li>
            ))}
          </ul>
        </section>
      )}
      {selectedSufficiency !== null && (
        <section className={`information-sufficiency information-sufficiency-${selectedSufficiency.level}`} aria-label="選定職缺的資料充分度">
          <h3>選定職缺的資料充分度</h3>
          <p>{selectedSufficiency.message}</p>
        </section>
      )}
      {displayedInformationIssues.length > 0 && (
        <section className="information-issues" aria-label="資料完整度與下一步">
          <h3>資料完整度與下一步</h3>
          <ul>
            {displayedInformationIssues.map((issue) => (
              <li key={`${issue.code}:${issue.source}`}>
                <div className="issue-heading">
                  <span className={`issue-status issue-status-${issue.status ?? issue.severity}`}>
                    {issue.status === "needs_strengthening"
                      ? "待補強"
                      : issue.severity === "blocking" ? "阻止分析" : "無法確認"}
                  </span>
                  <strong>{issue.message}</strong>
                </div>
                <p>來源：{issue.source}</p>
                <p>影響：{issue.impact}</p>
                {(issue.evidence?.length ?? 0) > 0 && <p>依據：{issue.evidence?.join("、")}</p>}
                <p>下一步：{issue.remedy}</p>
              </li>
            ))}
          </ul>
        </section>
      )}
      {analysis !== null && (
        <section className="analysis-panel" aria-label="GitHub 分析來源">
          <h3>GitHub 分析來源</h3>
          {analysis.repository_evidence.length === 0
            ? <p>本次未納入 GitHub repository。</p>
            : <ul className="analysis-list">{analysis.repository_evidence.map((item) => (
              <li key={`${item.repository}:${item.commit}`}>
                <strong>{item.repository}</strong>
              </li>
            ))}</ul>}
          {(analysis.repository_warnings?.length ?? 0) > 0 && (
            <p className="notice">部分 GitHub repository 無法讀取，已改以履歷與職缺繼續分析：{analysis.repository_warnings?.join(" ")}</p>
          )}
        </section>
      )}
      {analysis !== null && selectedJobId !== null && resumeVersionId !== null && (
        <InterviewPanel
          selectedJobId={selectedJobId}
          resumeVersionId={resumeVersionId}
          repositories={analysis.repository_evidence.map((item) => item.repository)}
          onFinished={(finishedInterview) => {
            void getAnalysisReportOptions(selectedJobId).then((options) => {
              setReportOptions(options);
              setReportInterviewId(finishedInterview.id);
            }).catch((error: unknown) => {
              setMessage(error instanceof Error ? error.message : "無法更新模擬面試版本");
            });
          }}
        />
      )}
      {analysis !== null && reportOptions !== null && (
        <section className="analysis-panel" aria-label="下載分析報告">
          <h3>下載分析報告</h3>
          <p>此 PDF 使用「開始分析」儲存的結果，不是個人資料匯出檔。</p>
          <label>分析報告版本
            <select value={reportAnalysisId ?? ""} onChange={(event) => {
              const id = Number(event.target.value); const chosen = reportOptions.analyses.find((item) => item.id === id);
              setReportAnalysisId(id); setReportInterviewId(null);
              if (chosen) setResumeVersionId(chosen.resume_version_id);
            }}>
              {reportOptions.analyses.map((item) => <option key={item.id} value={item.id}>第 {item.version} 版（{item.score}%）</option>)}
            </select>
          </label>
          <label>履歷版本
            <select value={reportOptions.analyses.find((item) => item.id === reportAnalysisId)?.resume_version_id ?? ""} disabled>
              {reportOptions.resumes.map((item) => <option key={item.id} value={item.id}>第 {item.version} 版</option>)}
            </select>
          </label>
          <label>模擬面試版本（可不選）
            <select value={reportInterviewId ?? ""} onChange={(event) => setReportInterviewId(event.target.value ? Number(event.target.value) : null)}>
              <option value="">不納入面試</option>
              {reportOptions.interviews.filter((item) => item.resume_version_id === reportOptions.analyses.find((analysisItem) => analysisItem.id === reportAnalysisId)?.resume_version_id).map((item) => <option key={item.id} value={item.id}>第 {item.version} 版（{item.status}）</option>)}
            </select>
          </label>
          <button type="button" disabled={busy || reportAnalysisId === null} onClick={() => {
            if (reportAnalysisId === null) return;
            setBusy(true); setMessage("");
            void downloadAnalysisReportPdf(reportAnalysisId, reportInterviewId ?? undefined).catch((error: unknown) => setMessage(error instanceof Error ? error.message : "下載失敗")).finally(() => setBusy(false));
          }}>下載分析報告 PDF</button>
        </section>
      )}
      {results.length > 0 && (
        <label>
          在目前結果中篩選
          <input value={localFilter} placeholder="職位、公司、地點、經驗或待遇" onChange={(event) => {
            setLocalFilter(event.target.value);
            setCurrentPage(1);
          }} />
        </label>
      )}
      <details>
        <summary>貼上職缺內容</summary>
        <label>職缺標題<input value={pastedTitle} onChange={(event) => setPastedTitle(event.target.value)} /></label>
        <label>原始連結<input value={pastedUrl} onChange={(event) => setPastedUrl(event.target.value)} /></label>
        <label>職缺內容<textarea value={pastedContent} onChange={(event) => setPastedContent(event.target.value)} rows={5} /></label>
        <button type="button" disabled={busy || !pastedTitle.trim() || !pastedUrl.trim() || !pastedContent.trim()} onClick={() => void importPasted()}>
          匯入職缺
        </button>
      </details>
      {isAnalysing && <p className="analysis-loading" role="status">正在載入 AI 履歷匹配分析…</p>}
      {analysis !== null && (
        <section className="analysis-panel" aria-label="初步履歷匹配分析">
          <div className="analysis-heading">
            <div>
              <p className="eyebrow">AI 分析報告</p>
              <h3>初步履歷匹配分析結果</h3>
            </div>
            <span className="analysis-status">分析完成</span>
          </div>
          <table className="analysis-table">
            <caption>履歷與目前選定職缺的分析結果</caption>
            <thead><tr><th>分析項目</th><th>分析結果</th></tr></thead>
            <tbody>
              <tr><th>本次分析職缺</th><td>{analysis.job_title || "未提供職缺名稱"}</td></tr>
              <tr><th>初步匹配建議</th><td className="analysis-score">{analysis.score}%</td></tr>
              <tr><th>履歷技能</th><td>{analysis.resume_skills.join("、") || "沒有辨識到技能"}</td></tr>
              <tr><th>職缺要求技能</th><td>{analysis.required_skills.join("、") || "沒有辨識到技能要求"}</td></tr>
              <tr><th>具體改善建議</th><td><ul className="analysis-list">{analysis.improvement_suggestions.map((item) => <li key={item}>{item}</li>)}</ul></td></tr>
              <tr><th>學歷背景評估</th><td>{analysis.education_assessment}</td></tr>
              <tr><th>學歷依據</th><td>{analysis.education_evidence.join("、") || "未從履歷原文辨識到學歷資訊"}</td></tr>
              <tr><th>外語能力評估</th><td>{analysis.language_assessment}</td></tr>
              <tr><th>履歷外語填寫狀態</th><td>{resumeLanguageEvidence.length > 0
                ? `履歷已填寫：${resumeLanguageEvidence.join("、")}`
                : "履歷未填寫可辨識的外語能力"}</td></tr>
              <tr><th>外語依據</th><td>{analysis.language_evidence.join("、") || "未從履歷原文辨識到外語資訊"}</td></tr>
              <tr><th>詳細說明</th><td>{analysis.explanation}</td></tr>
            </tbody>
          </table>
        </section>
      )}
      {results.length > 0 && (
        <div className="table-scroll">
          <table>
            <thead>
              <tr>
                <th>來源</th><th><button className="table-sort" type="button" onClick={() => changeSort("title")}>職位名稱{sortIndicator("title")}</button></th>
                <th><button className="table-sort" type="button" onClick={() => changeSort("location")}>工作地點{sortIndicator("location")}</button></th>
                <th><button className="table-sort" type="button" onClick={() => changeSort("experience")}>工作經驗{sortIndicator("experience")}</button></th>
                <th><button className="table-sort" type="button" onClick={() => changeSort("salary")}>工作待遇{sortIndicator("salary")}</button></th>
                <th><button className="table-sort" type="button" onClick={() => changeSort("company")}>公司名稱{sortIndicator("company")}</button></th><th>應徵人數</th>
                <th>操作</th>
              </tr>
            </thead>
            <tbody>
              {visibleResults.map((job) => (
                <tr key={`${job.source}:${job.external_id}`}>
                  <td>{job.source}</td><td><a href={job.url} target="_blank" rel="noreferrer">{job.title}</a></td>
                  <td>{job.location || "未提供"}</td>
                  <td>{job.experience || "未提供"}</td>
                  <td>{job.salary || "未提供"}</td>
                  <td>{job.company || "未提供"}</td>
                  <td>{job.source !== "1111"
                    ? (job.applicant_count || "未提供")
                    : detailStatus[jobKey(job)] === "loaded"
                      ? (job.applicant_count || "未提供")
                      : detailStatus[jobKey(job)] === "failed"
                        ? `${job.applicant_count || "未提供"}（搜尋頁區間）`
                        : "查詢精確人數中…"}</td>
                  <td>
                    <button type="button" disabled={busy} onClick={() => void chooseJob(job)}>{selected === job.external_id ? "已選定" : "選定職缺"}</button>
                    <button type="button" disabled={selected !== job.external_id || busy || !hasResumeVersion || selectedSufficiency?.can_analyze === false} onClick={() => void analyseSelected()}>開始分析</button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
          {pageCount > 1 && (
            <nav className="pagination" aria-label="職缺搜尋結果頁碼">
              <button type="button" disabled={currentPage === 1} onClick={() => setCurrentPage((page) => page - 1)}>上一頁</button>
              {Array.from({ length: pageCount }, (_, index) => index + 1).map((page) => (
                <button className={page === currentPage ? "active-page" : ""} type="button" key={page} onClick={() => setCurrentPage(page)}>{page}</button>
              ))}
              <button type="button" disabled={currentPage === pageCount} onClick={() => setCurrentPage((page) => page + 1)}>下一頁</button>
            </nav>
          )}
        </div>
      )}
    </section>
  );
}
