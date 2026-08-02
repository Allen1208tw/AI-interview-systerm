import { useState } from "react";

import { listVersions } from "../documents/api";
import { analyseJob, importJob, searchJobs, selectJob, type JobListing } from "./api";

export function JobsPanel() {
  const [keyword, setKeyword] = useState("");
  const [results, setResults] = useState<JobListing[]>([]);
  const [message, setMessage] = useState("");
  const [busy, setBusy] = useState(false);
  const [selected, setSelected] = useState<string | null>(null);
  const [selectedJobId, setSelectedJobId] = useState<number | null>(null);
  const [analysis, setAnalysis] = useState<{
    score: number;
    matched_terms: string[];
    missing_terms: string[];
  } | null>(null);
  const [pastedTitle, setPastedTitle] = useState("");
  const [pastedUrl, setPastedUrl] = useState("");
  const [pastedContent, setPastedContent] = useState("");

  async function submit() {
    setBusy(true);
    setMessage("");
    try {
      setResults(await searchJobs(keyword));
      setSelected(null);
    } catch (error) {
      setMessage(error instanceof Error ? error.message : "職缺搜尋失敗");
    } finally {
      setBusy(false);
    }
  }

  async function importPasted() {
    setBusy(true);
    setMessage("");
    try {
      const imported = await importJob({ title: pastedTitle, url: pastedUrl, content: pastedContent });
      setResults((current) => [imported, ...current]);
      const chosen = await selectJob(imported);
      setSelected(imported.external_id);
      setSelectedJobId(chosen.id ?? null);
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
    } catch (error) {
      setMessage(error instanceof Error ? error.message : "職缺選定失敗");
    } finally {
      setBusy(false);
    }
  }

  async function analyseSelected() {
    if (selectedJobId === null) return;
    setBusy(true);
    setMessage("");
    try {
      const versions = await listVersions("resume");
      if (versions.length === 0) throw new Error("請先上傳履歷");
      setAnalysis(await analyseJob(selectedJobId, versions[0].id));
    } catch (error) {
      setMessage(error instanceof Error ? error.message : "履歷分析失敗");
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="panel">
      <h2>搜尋職缺</h2>
      <label>
        職缺關鍵字
        <input
          value={keyword}
          placeholder="例如：Python 後端工程師"
          onChange={(event) => setKeyword(event.target.value)}
        />
      </label>
      <button type="button" disabled={busy || !keyword.trim()} onClick={() => void submit()}>
        {busy ? "搜尋中…" : "搜尋職缺"}
      </button>
      {message && <p className="notice">{message}</p>}
      <details>
        <summary>貼上職缺內容</summary>
        <label>職缺標題<input value={pastedTitle} onChange={(event) => setPastedTitle(event.target.value)} /></label>
        <label>原始連結<input value={pastedUrl} onChange={(event) => setPastedUrl(event.target.value)} /></label>
        <label>職缺內容<textarea value={pastedContent} onChange={(event) => setPastedContent(event.target.value)} rows={5} /></label>
        <button type="button" disabled={busy || !pastedTitle.trim() || !pastedUrl.trim() || !pastedContent.trim()} onClick={() => void importPasted()}>
          匯入職缺
        </button>
      </details>
      {results.map((job) => (
        <article className="document-version" key={`${job.source}:${job.external_id}`}>
          <strong>{job.title}</strong>
          <span>{job.source}</span>
          <p>{[job.company, job.location, job.summary].filter(Boolean).join("｜")}</p>
          <a href={job.url} target="_blank" rel="noreferrer">查看原始職缺</a>
          <button type="button" disabled={busy} onClick={() => void chooseJob(job)}>
            {selected === job.external_id ? "已選定" : "選定職缺"}
          </button>
          <button type="button" disabled={selected !== job.external_id || busy} onClick={() => void analyseSelected()}>
            開始分析
          </button>
          {analysis && selected === job.external_id && (
            <p className="notice">
              匹配度：{analysis.score}%｜符合：{analysis.matched_terms.join(", ") || "無"}｜待補強：
              {analysis.missing_terms.join(", ") || "無"}
            </p>
          )}
        </article>
      ))}
    </section>
  );
}
