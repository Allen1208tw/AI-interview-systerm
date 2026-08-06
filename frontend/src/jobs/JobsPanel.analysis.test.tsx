import { fireEvent, render, screen } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { listVersions } from "../documents/api";
import { JobsPanel } from "./JobsPanel";
import {
  analyseJob,
  InformationIssuesError,
  loadJobDetails,
  searchJobs,
  selectJob,
} from "./api";

vi.mock("../documents/api", () => ({ listVersions: vi.fn() }));
vi.mock("./api", async (importOriginal) => {
  const actual = await importOriginal<typeof import("./api")>();
  return {
    ...actual,
    analyseJob: vi.fn(),
    importJob: vi.fn(),
    loadJobDetails: vi.fn(),
    searchJobs: vi.fn(),
    selectJob: vi.fn(),
  };
});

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
      language_evidence: ["職缺原文：[外語能力] 英文中等", "履歷原文：TOEIC 850"],
      job_requirement_evidence: ["Python"],
      information_issues: [
        {
          code: "education_evidence_unknown",
          severity: "unknown",
          status: "unknown",
          message: "職缺明示碩士門檻，但履歷沒有可辨識的最高學位，無法確認是否符合。",
          impact: "學歷條件不納入確定結論。",
          source: "resume",
          remedy: "請補上最高學位、學校、科系與畢業年份。",
          evidence: ["職缺原文：學歷要求：碩士以上"],
        },
        {
          code: "skill_evidence_missing",
          severity: "unknown",
          status: "needs_strengthening",
          message: "履歷未出現 Python 的可辨識證據，目前列為待補強。",
          impact: "不會阻止初步分析。",
          source: "resume",
          remedy: "請補上相關專案或工作成果。",
          evidence: ["職缺原文：[電腦專長] Python"],
        },
      ],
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
    expect(screen.getByText("職缺原文：[外語能力] 英文中等、履歷原文：TOEIC 850")).toBeInTheDocument();
    expect(screen.getByText("無法確認")).toBeInTheDocument();
    expect(screen.getByText("待補強")).toBeInTheDocument();
    expect(screen.getByText(/履歷未出現 Python/)).toBeInTheDocument();
    expect(screen.getByText(/請補上相關專案或工作成果/)).toBeInTheDocument();
    expect(screen.queryByText("職缺要求依據")).not.toBeInTheDocument();
  });

  it("shows structured blocking issues returned by the analysis API", async () => {
    vi.mocked(analyseJob).mockRejectedValueOnce(new InformationIssuesError(
      "選定職缺沒有正文內容。",
      [{
        code: "job_content_missing",
        severity: "blocking",
        status: "blocking",
        message: "選定職缺沒有正文內容。",
        impact: "無法從職缺原文辨識要求。",
        source: "job",
        remedy: "請重新取得職缺詳情，或貼上標題、原始連結與完整內容。",
        evidence: [],
      }],
    ));
    render(<JobsPanel />);

    fireEvent.change(screen.getByRole("textbox", { name: "職缺關鍵字" }), {
      target: { value: "工程師" },
    });
    fireEvent.click(screen.getByRole("button", { name: "搜尋職缺" }));
    await screen.findByText(job.title);
    fireEvent.click(screen.getByRole("button", { name: "選定職缺" }));
    await screen.findByRole("button", { name: "已選定" });
    fireEvent.click(screen.getByRole("checkbox", { name: /將傳送至 OpenAI/ }));
    fireEvent.click(screen.getByRole("button", { name: "開始分析" }));

    expect(await screen.findByText("阻止分析")).toBeInTheDocument();
    expect(screen.getAllByText("選定職缺沒有正文內容。")).toHaveLength(2);
    expect(screen.getByText(/貼上標題、原始連結與完整內容/)).toBeInTheDocument();
  });

  it("shows blocking next steps before analysis when job or resume is missing", async () => {
    vi.mocked(listVersions).mockResolvedValue([]);
    render(<JobsPanel />);

    fireEvent.change(screen.getByRole("textbox", { name: "職缺關鍵字" }), {
      target: { value: "工程師" },
    });
    fireEvent.click(screen.getByRole("button", { name: "搜尋職缺" }));
    await screen.findByText(job.title);
    expect(screen.getByText("尚未選定職缺。")).toBeInTheDocument();
    expect(screen.getByText(/請從搜尋結果選定職缺/)).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "選定職缺" }));
    await screen.findByRole("button", { name: "已選定" });
    expect(screen.getByText("尚未選擇可分析的履歷版本。")).toBeInTheDocument();
    expect(screen.getByText(/請先上傳或選擇一份履歷版本/)).toBeInTheDocument();
  });
});
