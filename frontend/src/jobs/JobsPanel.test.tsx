import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { JobsPanel } from "./JobsPanel";
import { loadJobDetails, searchJobs } from "./api";

vi.mock("../documents/api", () => ({
  listVersions: vi.fn().mockResolvedValue([]),
}));

vi.mock("./api", () => ({
  analyseJob: vi.fn(),
  importJob: vi.fn(),
  loadJobDetails: vi.fn(),
  searchJobs: vi.fn(),
  selectJob: vi.fn(),
}));

const coarseJob = {
  source: "1111",
  external_id: "132778552",
  title: "Python engineer",
  company: "Example company",
  location: "台北市",
  experience: "2 years",
  salary: "面議",
  summary: "",
  url: "https://www.1111.com.tw/job/132778552/",
  applicant_count: "0-10 人",
  applicant_count_kind: "search_range" as const,
};

describe("JobsPanel applicant counts", () => {
  beforeEach(() => {
    vi.mocked(searchJobs).mockResolvedValue({
      results: [coarseJob],
      source_status: { "1111": "ok" },
    });
    vi.mocked(loadJobDetails).mockResolvedValue([
      {
        ...coarseJob,
        applicant_count: "1 ~ 5 人",
        applicant_count_kind: "detail_exact",
      },
    ]);
  });

  it("replaces the search-page range with the precise detail-page count", async () => {
    render(<JobsPanel />);

    fireEvent.change(screen.getByRole("textbox", { name: "職缺關鍵字" }), {
      target: { value: "Python" },
    });
    fireEvent.click(screen.getByRole("button", { name: "搜尋職缺" }));

    await waitFor(() => expect(loadJobDetails).toHaveBeenCalledWith([coarseJob]));
    expect(await screen.findByText("1 ~ 5 人")).toBeInTheDocument();
    expect(screen.queryByText("0-10 人")).not.toBeInTheDocument();
  });

  it("labels the search-page range when 1111 blocks precise detail loading", async () => {
    vi.mocked(loadJobDetails).mockResolvedValue([
      {
        ...coarseJob,
        applicant_count: "",
        applicant_count_kind: "unavailable",
      },
    ]);
    render(<JobsPanel />);

    fireEvent.change(screen.getByRole("textbox", { name: "職缺關鍵字" }), {
      target: { value: "Python" },
    });
    fireEvent.click(screen.getByRole("button", { name: "搜尋職缺" }));

    expect(await screen.findByText("0-10 人（搜尋頁區間）")).toBeInTheDocument();
    expect(screen.queryByText("0-10 人", { exact: true })).not.toBeInTheDocument();
  });

  it("paginates every crawled result without an artificial final page", async () => {
    const results = Array.from({ length: 12 }, (_, index) => ({
      ...coarseJob,
      source: "104",
      external_id: `job-${index + 1}`,
      title: `Python result ${String(index + 1).padStart(2, "0")}`,
      url: `https://www.104.com.tw/job/job-${index + 1}`,
    }));
    vi.mocked(searchJobs).mockResolvedValue({ results, source_status: { "104": "ok" } });

    render(<JobsPanel />);
    fireEvent.change(screen.getByRole("textbox", { name: "職缺關鍵字" }), {
      target: { value: "Python" },
    });
    fireEvent.click(screen.getByRole("button", { name: "搜尋職缺" }));

    expect(await screen.findByText("Python result 01")).toBeInTheDocument();
    expect(screen.queryByText("Python result 12")).not.toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "2" }));
    expect(await screen.findByText("Python result 12")).toBeInTheDocument();
  });
});
