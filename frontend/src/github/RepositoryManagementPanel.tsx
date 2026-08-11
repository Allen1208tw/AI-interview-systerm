import { useCallback, useEffect, useMemo, useRef, useState } from "react";

import {
  beginGitHubInstallation,
  completeGitHubInstallation,
  disconnectGitHubInstallation,
  listGitHubInstallations,
  listGitHubRepositories,
  removeGitHubRepository,
  type GitHubInstallation,
  type GitHubRepository,
} from "./api";

export type RepositorySelection = {
  repositoryId: number;
  repository: string;
  visibility: "public" | "private";
  branch: string;
  commit: string | null;
  paths: string[];
};

type SelectionDraft = RepositorySelection & { pathText: string };
type RetentionChoice = "preserve" | "delete";

/**
 * GitHub returns to the site root in a new window. That window has the
 * session cookie but not the opener's in-memory React account state, so the
 * callback must not depend on the member-only repository panel being shown.
 */
export function GitHubInstallationCallback() {
  const handled = useRef(false);
  const [message, setMessage] = useState("");

  useEffect(() => {
    if (handled.current) return;
    const params = new URLSearchParams(window.location.search);
    const state = params.get("state");
    const installationId = Number(params.get("installation_id"));
    if (!state || !Number.isInteger(installationId) || installationId <= 0) return;

    handled.current = true;
    let active = true;
    const opener = window.opener;
    void completeGitHubInstallation(state, installationId)
      .then(() => {
        window.history.replaceState({}, "", window.location.pathname);
        if (opener) {
          opener.postMessage({ type: "github-installation-complete" }, window.location.origin);
          window.close();
          return;
        }
        if (active) setMessage("GitHub App connected. You can close this page and return to the app.");
      })
      .catch((error: unknown) => {
        if (active) {
          setMessage(error instanceof Error ? error.message : "Unable to complete the GitHub App connection.");
        }
      });
    return () => {
      active = false;
    };
  }, []);

  return message ? <p className="summary" role="status">{message}</p> : null;
}

function normalisePaths(value: string): string[] {
  return value
    .split("\n")
    .map((item) => item.trim().replace(/^\.\//, "").replace(/\/+$/, ""))
    .filter((item) => item.length > 0 && !item.startsWith("/") && !item.split("/").includes(".."));
}

export function RepositoryManagementPanel({
  onRepositorySelectionsChange,
}: {
  onRepositorySelectionsChange?: (selections: RepositorySelection[]) => void;
}) {
  const [installations, setInstallations] = useState<GitHubInstallation[]>([]);
  const [repositories, setRepositories] = useState<GitHubRepository[]>([]);
  const [selections, setSelections] = useState<Record<number, SelectionDraft>>({});
  const [retention, setRetention] = useState<Record<number, RetentionChoice>>({});
  const [message, setMessage] = useState("");
  const [busy, setBusy] = useState(false);
  const callbackHandled = useRef(false);

  const refresh = useCallback(async () => {
    const [nextInstallations, nextRepositories] = await Promise.all([
      listGitHubInstallations(),
      listGitHubRepositories(),
    ]);
    setInstallations(nextInstallations);
    setRepositories(nextRepositories);
  }, []);

  useEffect(() => {
    // This initial remote-load effect owns the resulting UI state.
    // eslint-disable-next-line react-hooks/set-state-in-effect
    void refresh().catch((error: unknown) => {
      setMessage(error instanceof Error ? error.message : "無法讀取 GitHub repository。");
    });
  }, [refresh]);

  useEffect(() => {
    function receiveInstallation(event: MessageEvent<unknown>) {
      if (event.origin !== window.location.origin) return;
      if (
        typeof event.data !== "object"
        || event.data === null
        || !("type" in event.data)
        || event.data.type !== "github-installation-complete"
      ) return;
      void refresh()
        .then(() => setMessage("GitHub App 已連結，請選擇要用於分析的 repository。"))
        .catch((error: unknown) => {
          setMessage(error instanceof Error ? error.message : "無法重新載入 GitHub repository。");
        });
    }
    window.addEventListener("message", receiveInstallation);
    return () => window.removeEventListener("message", receiveInstallation);
  }, [refresh]);

  useEffect(() => {
    if (callbackHandled.current || window.location.search.includes("state=")) return;
    const params = new URLSearchParams(window.location.search);
    const state = params.get("state");
    const installationId = Number(params.get("installation_id"));
    if (!state || !Number.isInteger(installationId) || installationId <= 0) return;

    callbackHandled.current = true;
    let active = true;
    // This callback owns its temporary busy and completion UI state.
    // eslint-disable-next-line react-hooks/set-state-in-effect
    setBusy(true);
    const opener = window.opener;
    void completeGitHubInstallation(state, installationId)
      .then(async () => {
        window.history.replaceState({}, "", window.location.pathname);
        await refresh();
        if (opener !== null) {
          opener.postMessage({ type: "github-installation-complete" }, window.location.origin);
          window.close();
          return;
        }
        if (active) setMessage("GitHub App 已連結，請選擇要用於分析的 repository。");
      })
      .catch((error: unknown) => {
        if (active) {
          setMessage(error instanceof Error ? error.message : "無法完成 GitHub App 連結，請再試一次。");
        }
      })
      .finally(() => {
        if (active) setBusy(false);
      });
    return () => {
      active = false;
    };
  }, [refresh]);

  const selectedRepositories = useMemo(
    () => Object.values(selections).map((selection) => ({
      repositoryId: selection.repositoryId,
      repository: selection.repository,
      visibility: selection.visibility,
      branch: selection.branch,
      commit: selection.commit,
      paths: selection.paths,
    })),
    [selections],
  );

  useEffect(() => {
    onRepositorySelectionsChange?.(selectedRepositories);
  }, [onRepositorySelectionsChange, selectedRepositories]);

  function toggleRepository(repository: GitHubRepository, checked: boolean) {
    setSelections((current) => {
      if (!checked) {
        const remaining = { ...current };
        delete remaining[repository.id];
        return remaining;
      }
      return {
        ...current,
        [repository.id]: {
          repositoryId: repository.id,
          repository: repository.repository,
          visibility: repository.visibility,
          branch: repository.default_branch,
          commit: null,
          paths: [],
          pathText: "",
        },
      };
    });
  }

  function updateSelection(repositoryId: number, changes: Partial<SelectionDraft>) {
    setSelections((current) => ({
      ...current,
      [repositoryId]: {
        ...current[repositoryId],
        ...changes,
      },
    }));
  }

  async function beginConnection() {
    setBusy(true);
    setMessage("");
    try {
      const { installation_url: installationUrl } = await beginGitHubInstallation();
      const popup = window.open(
        installationUrl,
        "github-app-installation",
        "popup=yes,width=760,height=780,resizable=yes,scrollbars=yes",
      );
      if (popup === null) {
        setMessage("瀏覽器封鎖 GitHub 授權視窗，請允許彈出視窗後再試一次。");
      } else {
        setMessage("GitHub 授權已在新視窗開啟；完成後會自動回到此頁。 ");
      }
    } catch (error) {
      setMessage(error instanceof Error ? error.message : "無法開始 GitHub App 連結。");
    } finally {
      setBusy(false);
    }
  }

  async function removeRepository(repositoryId: number) {
    setBusy(true);
    setMessage("");
    try {
      await removeGitHubRepository(repositoryId);
      setSelections((current) => {
        const remaining = { ...current };
        delete remaining[repositoryId];
        return remaining;
      });
      await refresh();
    } catch (error) {
      setMessage(error instanceof Error ? error.message : "無法移除 repository。");
    } finally {
      setBusy(false);
    }
  }

  async function disconnect(installationId: number) {
    setBusy(true);
    setMessage("");
    try {
      await disconnectGitHubInstallation(installationId, retention[installationId] === "delete");
      setSelections({});
      await refresh();
      setMessage("GitHub App 已解除連結。");
    } catch (error) {
      setMessage(error instanceof Error ? error.message : "無法解除 GitHub App 連結。");
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="panel repository-management" aria-labelledby="repository-management-title">
      <h2 id="repository-management-title">GitHub 作品集</h2>
      <p className="privacy-note">
        這裡使用 GitHub App，不會顯示或保存存取 token。公開 repository 的選取內容可送交 AI
        語意分析；私有 repository 僅在系統內萃取結構化證據，原始碼不會離開系統，也不會保存。
      </p>
      {message && <p className="notice" role="status">{message}</p>}
      <button type="button" disabled={busy} onClick={() => void beginConnection()}>
        連結 GitHub App
      </button>

      {installations.map((installation) => (
        <article className="repository-installation" key={installation.id}>
          <h3>{installation.account_login}</h3>
          <p>已授權 {installation.repositories.length} 個 repository。</p>
          <fieldset className="disconnect-options">
            <legend>解除連結後的既有分析結果</legend>
            <label className="checkbox">
              <input
                type="radio"
                name={`retention-${installation.id}`}
                checked={(retention[installation.id] ?? "preserve") === "preserve"}
                onChange={() => setRetention((current) => ({ ...current, [installation.id]: "preserve" }))}
              />
              <span>保留結果與證據摘要，並標示 GitHub 已解除連結</span>
            </label>
            <label className="checkbox">
              <input
                type="radio"
                name={`retention-${installation.id}`}
                checked={retention[installation.id] === "delete"}
                onChange={() => setRetention((current) => ({ ...current, [installation.id]: "delete" }))}
              />
              <span>刪除使用這些 repository 的既有匹配結果</span>
            </label>
          </fieldset>
          <button className="danger-button" type="button" disabled={busy} onClick={() => void disconnect(installation.id)}>
            解除 GitHub App 連結
          </button>
        </article>
      ))}

      {repositories.length > 0 && (
        <section aria-labelledby="repository-selection-title">
          <h3 id="repository-selection-title">選擇本次分析的作品證據</h3>
          <p className="field-hint">只會列出 GitHub App 已授權的 repository；可多選，未選取的 repository 不會納入分析。</p>
          <ul className="repository-list">
            {repositories.map((repository) => {
              const selection = selections[repository.id];
              return (
                <li key={repository.id}>
                  <label className="checkbox repository-choice">
                    <input
                      type="checkbox"
                      checked={selection !== undefined}
                      onChange={(event) => toggleRepository(repository, event.target.checked)}
                    />
                    <span>
                      <strong>{repository.repository}</strong>（{repository.visibility === "private" ? "私有" : "公開"}）
                    </span>
                  </label>
                  {selection && (
                    <div className="repository-scope">
                      <label>
                        分支
                        <input
                          value={selection.branch}
                          onChange={(event) => updateSelection(repository.id, { branch: event.target.value, commit: null })}
                          placeholder={repository.default_branch}
                        />
                      </label>
                      <label>
                        特定 commit（選填，優先於分支）
                        <input
                          value={selection.commit ?? ""}
                          onChange={(event) => updateSelection(repository.id, { commit: event.target.value || null })}
                          placeholder="例如 a1b2c3d"
                        />
                      </label>
                      <label>
                        額外納入的目錄或檔案（每行一項，選填）
                        <textarea
                          value={selection.pathText}
                          rows={3}
                          placeholder={"src/\npyproject.toml"}
                          onChange={(event) => updateSelection(repository.id, {
                            pathText: event.target.value,
                            paths: normalisePaths(event.target.value),
                          })}
                        />
                      </label>
                      <p className="field-hint">不可使用絕對路徑或上層路徑；後續分析只讀取你選定範圍內的安全文字檔。</p>
                      <button type="button" className="text-button" disabled={busy} onClick={() => void removeRepository(repository.id)}>
                        自 GitHub App 移除此 repository
                      </button>
                    </div>
                  )}
                </li>
              );
            })}
          </ul>
        </section>
      )}
    </section>
  );
}
