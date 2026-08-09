import { fireEvent, render, screen } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { listVersions } from "../documents/api";
import { analyseJob, loadJobDetails, searchJobs, selectJob } from "./api";
import { JobsPanel } from "./JobsPanel";

vi.mock("../documents/api", () => ({ listVersions: vi.fn() }));
vi.mock("./api", async (importOriginal) => ({
  ...(await importOriginal<typeof import("./api")>()),
  analyseJob: vi.fn(), importJob: vi.fn(), loadJobDetails: vi.fn(), searchJobs: vi.fn(), selectJob: vi.fn(),
}));

const job = {
  source: "1111", external_id: "python-job", title: "Python Engineer", company: "Example",
  location: "Taipei", experience: "2 years", salary: "Negotiable", summary: "Python FastAPI",
  url: "https://www.1111.com.tw/job/python-job/",
};

describe("JobsPanel initial analysis entry", () => {
  beforeEach(() => {
    vi.mocked(listVersions).mockResolvedValue([{ id: 1 }] as never);
    vi.mocked(searchJobs).mockResolvedValue({ results: [job], source_status: { "1111": "ok" } });
    vi.mocked(loadJobDetails).mockResolvedValue([job]);
    vi.mocked(selectJob).mockResolvedValue({ ...job, id: 7 });
    vi.mocked(analyseJob).mockResolvedValue({
      job_title: job.title, score: 80, resume_skills: ["Python"], required_skills: ["FastAPI"],
      improvement_suggestions: [], education_assessment: "OK", language_assessment: "OK",
      education_evidence: [], language_evidence: [], explanation: "Initial comparison", information_issues: [],
      matched_terms: [], missing_terms: [], job_language_requirement: "",
      job_requirement_evidence: [],
      repository_evidence: [
        {
          repository: "octo/demo", visibility: "public", branch: "main",
          commit: "abc", paths: ["README.md"],
        },
      ],
    });
  });

  it("shows the initial comparison after selecting a job", async () => {
    render(<JobsPanel repositories={[{ repositoryId: 1, repository: "octo/demo", visibility: "public", branch: "main", commit: "abc", paths: [] }]} />);
    fireEvent.change(screen.getByRole("textbox", { name: "職缺關鍵字" }), { target: { value: "Python" } });
    fireEvent.click(screen.getByRole("button", { name: "搜尋職缺" }));
    await screen.findByText(job.title);
    fireEvent.click(screen.getByRole("button", { name: "選定職缺" }));
    await screen.findByRole("button", { name: "已選定" });
    fireEvent.click(screen.getByRole("button", { name: "開始分析" }));

    expect(await screen.findByRole("heading", { name: "初步履歷匹配分析結果" })).toBeInTheDocument();
    expect(screen.getByText("octo/demo")).toBeInTheDocument();
    expect(screen.queryByText("README.md")).not.toBeInTheDocument();
    expect(analyseJob).toHaveBeenCalledWith(7, 1, expect.arrayContaining([expect.objectContaining({ repository: "octo/demo" })]));
  });
});
