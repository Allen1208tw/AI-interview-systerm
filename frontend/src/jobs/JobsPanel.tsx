import { useState } from "react";

import { searchJobs, type JobListing } from "./api";

export function JobsPanel() {
  const [keyword, setKeyword] = useState("");
  const [results, setResults] = useState<JobListing[]>([]);
  const [message, setMessage] = useState("");
  const [busy, setBusy] = useState(false);
  const [selected, setSelected] = useState<string | null>(null);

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
      {results.map((job) => (
        <article className="document-version" key={`${job.source}:${job.external_id}`}>
          <strong>{job.title}</strong>
          <span>{job.source}</span>
          <p>{[job.company, job.location, job.summary].filter(Boolean).join("｜")}</p>
          <a href={job.url} target="_blank" rel="noreferrer">查看原始職缺</a>
          <button type="button" onClick={() => setSelected(job.external_id)}>
            {selected === job.external_id ? "已選定" : "選定職缺"}
          </button>
          <button type="button" disabled={selected !== job.external_id}>
            開始分析
          </button>
        </article>
      ))}
    </section>
  );
}
