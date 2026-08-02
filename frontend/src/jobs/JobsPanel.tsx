import { useState } from "react";

import { listVersions } from "../documents/api";
import { analyseJob, importJob, searchJobs, selectJob, type JobListing } from "./api";

export function JobsPanel() {
  const [keyword, setKeyword] = useState("");
  const [locations, setLocations] = useState<string[]>([]);
  const [results, setResults] = useState<JobListing[]>([]);
  const [message, setMessage] = useState("");
  const [busy, setBusy] = useState(false);
  const [selected, setSelected] = useState<string | null>(null);
  const [selectedJobId, setSelectedJobId] = useState<number | null>(null);
  const [analysis, setAnalysis] = useState<number | null>(null);
  const [pastedTitle, setPastedTitle] = useState("");
  const [pastedUrl, setPastedUrl] = useState("");
  const [pastedContent, setPastedContent] = useState("");

  async function submit() {
    setBusy(true);
    setMessage("");
    setAnalysis(null);
    try {
      setResults(await searchJobs(keyword, locations));
      setSelected(null);
      setSelectedJobId(null);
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
      const chosen = await selectJob(imported);
      setResults((current) => [chosen, ...current]);
      setSelected(chosen.external_id);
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
      const result = await analyseJob(selectedJobId, versions[0].id);
      setAnalysis(result.score);
      setMessage(`符合項目：${result.matched_terms.join(", ") || "無"}；待補強：${result.missing_terms.join(", ") || "無"}`);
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
        <input value={keyword} placeholder="例如：Python 後端工程師" onChange={(event) => setKeyword(event.target.value)} />
      </label>
      <label>
        工作地點
        <select multiple value={locations} aria-label="工作地點（可複選）" onChange={(event) => setLocations(Array.from(event.target.selectedOptions, (option) => option.value))}>
          <option value="台北市">台北市</option>
          <option value="新北市">新北市</option>
          <option value="桃園市">桃園市</option>
          <option value="台中市">台中市</option>
          <option value="台南市">台南市</option>
          <option value="高雄市">高雄市</option>
          <option value="新竹市">新竹市</option>
          <option value="新竹縣">新竹縣</option>
          <option value="基隆市">基隆市</option>
          <option value="宜蘭縣">宜蘭縣</option>
          <option value="花蓮縣">花蓮縣</option>
          <option value="台東縣">台東縣</option>
          <option value="苗栗縣">苗栗縣</option>
          <option value="彰化縣">彰化縣</option>
          <option value="南投縣">南投縣</option>
          <option value="雲林縣">雲林縣</option>
          <option value="嘉義市">嘉義市</option>
          <option value="嘉義縣">嘉義縣</option>
          <option value="屏東縣">屏東縣</option>
        </select>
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
      {results.length > 0 && (
        <div className="table-scroll">
          <table>
            <thead>
              <tr><th>職位名稱</th><th>工作地點</th><th>工作經驗</th><th>工作待遇</th><th>公司名稱</th><th>操作</th></tr>
            </thead>
            <tbody>
              {results.map((job) => (
                <tr key={`${job.source}:${job.external_id}`}>
                  <td><a href={job.url} target="_blank" rel="noreferrer">{job.title}</a></td>
                  <td>{job.location || "未提供"}</td>
                  <td>{job.experience || "未提供"}</td>
                  <td>{job.salary || "未提供"}</td>
                  <td>{job.company || "未提供"}</td>
                  <td>
                    <button type="button" disabled={busy} onClick={() => void chooseJob(job)}>{selected === job.external_id ? "已選定" : "選定職缺"}</button>
                    <button type="button" disabled={selected !== job.external_id || busy} onClick={() => void analyseSelected()}>開始分析</button>
                    {analysis !== null && selected === job.external_id && <span>{analysis}%</span>}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}
