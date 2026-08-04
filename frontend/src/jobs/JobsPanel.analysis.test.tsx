import { fireEvent, render, screen } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { listVersions } from "../documents/api";
import { JobsPanel } from "./JobsPanel";
import { analyseJob, loadJobDetails, searchJobs, selectJob } from "./api";

vi.mock("../documents/api", () => ({ listVersions: vi.fn() }));
vi.mock("./api", () => ({
  analyseJob: vi.fn(),
  importJob: vi.fn(),
  loadJobDetails: vi.fn(),
  searchJobs: vi.fn(),
  selectJob: vi.fn(),
}));

const job = {
  source: "1111",
  external_id: "language-job",
  title: "國際技術工程師",
  company: "Example",
  location: "台北市",
  experience: "2年以上",
  salary: "面議",
  summary: "",
  url: "https://www.1111.com.tw/job/language-job/",
};

describe("JobsPanel language assessment presentation", () => {
  beforeEach(() => {
    vi.mocked(listVersions).mockResolvedValue([{ id: 1 }] as never);
    vi.mocked(searchJobs).mockResolvedValue({ results: [job], source_status: { "1111": "ok" } });
    vi.mocked(loadJobDetails).mockResolvedValue([job]);
    vi.mocked(selectJob).mockResolvedValue({ ...job, id: 7 });
    vi.mocked(analyseJob).mockResolvedValue({
      job_title: job.title,
      job_language_requirement: "英文 聽｜中等、說｜中等、讀｜中等、寫｜中等",
      score: 70,
      matched_terms: [],
      missing_terms: [],
      resume_skills: [],
      required_skills: [],
      explanation: "分析完成",
      improvement_suggestions: [],
      education_assessment: "符合",
      language_assessment: "履歷已提供英文能力。",
      education_evidence: [],
      language_evidence: ["職缺要求：英文中等", "履歷證據：TOEIC 850"],
      job_requirement_evidence: ["Python"],
    });
  });

  it("requires consent before analysis and then shows resume language completion", async () => {
    render(<JobsPanel />);

    fireEvent.change(screen.getByRole("textbox", { name: "職缺關鍵字" }), {
      target: { value: "工程師" },
    });
    fireEvent.click(screen.getByRole("button", { name: "搜尋職缺" }));
    await screen.findByText(job.title);
    fireEvent.click(screen.getByRole("button", { name: "選定職缺" }));
    await screen.findByRole("button", { name: "已選定" });
    const analyseButton = screen.getByRole("button", { name: "開始分析" });
    expect(analyseButton).toBeDisabled();
    fireEvent.click(screen.getByRole("checkbox", { name: /將傳送至 OpenAI/ }));
    expect(analyseButton).toBeEnabled();
    fireEvent.click(analyseButton);

    expect(await screen.findByText("履歷已填寫：TOEIC 850")).toBeInTheDocument();
    expect(screen.getByText("職缺要求：英文中等、履歷證據：TOEIC 850")).toBeInTheDocument();
    expect(screen.queryByText("職缺要求依據")).not.toBeInTheDocument();
  });
});
