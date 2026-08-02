import { useCallback, useEffect, useState } from "react";

import {
  confirmVersion,
  createVersion,
  deleteVersion,
  listVersions,
  reparseVersion,
  type DocumentKind,
  type DocumentVersion,
} from "./api";
import { sourceTypeForFilename } from "./upload";

function readFile(file: File): Promise<string> {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(String(reader.result).split(",")[1] ?? "");
    reader.onerror = () => reject(new Error("無法讀取文件"));
    reader.readAsDataURL(file);
  });
}

function readTextFile(file: File): Promise<string> {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(String(reader.result));
    reader.onerror = () => reject(new Error("無法讀取文字文件"));
    reader.readAsText(file);
  });
}

export function DocumentsPanel() {
  const [kind, setKind] = useState<DocumentKind>("resume");
  const [text, setText] = useState("");
  const [file, setFile] = useState<File | null>(null);
  const [versions, setVersions] = useState<DocumentVersion[]>([]);
  const [message, setMessage] = useState("");
  const [busy, setBusy] = useState(false);

  const refresh = useCallback(async () => {
    setVersions(await listVersions(kind));
  }, [kind]);

  useEffect(() => {
    // Loading remote versions is the external synchronization this effect owns.
    // eslint-disable-next-line react-hooks/set-state-in-effect
    void refresh().catch((error: unknown) =>
      setMessage(error instanceof Error ? error.message : "載入失敗"),
    );
  }, [refresh]);

  async function submit() {
    setBusy(true);
    setMessage("");
    try {
      const payload = file
        ? sourceTypeForFilename(file.name) === "text"
          ? { kind, source_type: "text" as const, raw_text: await readTextFile(file), filename: file.name }
          : {
              kind,
              source_type: sourceTypeForFilename(file.name),
              content_base64: await readFile(file),
              filename: file.name,
            }
        : { kind, source_type: "text" as const, raw_text: text };
      await createVersion(payload);
      setText("");
      setFile(null);
      setMessage("已建立新版本，請檢查解析內容後確認");
      await refresh();
    } catch (error) {
      setMessage(error instanceof Error ? error.message : "文件操作失敗");
    } finally {
      setBusy(false);
    }
  }

  async function confirm(id: number) {
    await confirmVersion(id);
    await refresh();
  }

  async function remove(id: number) {
    await deleteVersion(id);
    await refresh();
  }

  async function reparse(id: number) {
    await reparseVersion(id);
    setMessage("已建立重新解析的新版本");
    await refresh();
  }

  return (
    <section className="panel">
      <h2>履歷與職缺資料</h2>
      {message && <p className="notice">{message}</p>}
      <label>
        資料類型
        <select value={kind} onChange={(event) => setKind(event.target.value as DocumentKind)}>
          <option value="resume">履歷</option>
          <option value="job">職缺</option>
        </select>
      </label>
      <label>
        上傳 PDF／DOCX
        <input type="file" accept=".txt,.pdf,.docx" onChange={(event) => setFile(event.target.files?.[0] ?? null)} />
      </label>
      {!file && (
        <label>
          或貼上文字
          <textarea value={text} onChange={(event) => setText(event.target.value)} rows={5} />
        </label>
      )}
      <button type="button" disabled={busy || (!file && !text.trim())} onClick={() => void submit()}>
        {busy ? "分析中…" : "分析文件"}
      </button>
      {versions.slice(0, 1).map((version) => (
        <article className="document-version" key={version.id}>
          <strong>第 {version.version} 版</strong>
          {version.needs_review && <span className="error">需要人工確認</span>}
          {kind === "resume" && <h3>履歷預覽</h3>}
          {kind === "resume" && (version.parsed_structure?.skills?.length ?? 0) > 0 && (
            <div className="skill-summary">
              <strong>關鍵技能</strong>
              <div className="skill-list">
                {version.parsed_structure?.skills?.map((skill) => <span key={skill}>{skill}</span>)}
              </div>
            </div>
          )}
          <details open={kind === "resume"}>
            <summary>查看解析後內容</summary>
            <pre className="document-preview">{version.parsed_text}</pre>
          </details>
          {!version.confirmed && <button type="button" onClick={() => void confirm(version.id)}>確認此版本</button>}
          <button type="button" onClick={() => void reparse(version.id)}>重新解析</button>
          <button type="button" className="danger-button" onClick={() => void remove(version.id)}>刪除</button>
        </article>
      ))}
    </section>
  );
}
