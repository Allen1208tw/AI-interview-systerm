import { act, fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import { getInterview, startInterview } from "./api";
import { InterviewPanel } from "./InterviewPanel";

vi.mock("./api", () => ({
  startInterview: vi.fn(),
  getInterview: vi.fn(),
  answerInterview: vi.fn(),
  transitionInterview: vi.fn(),
}));

describe("InterviewPanel", () => {
  it("shows the fixed interview inputs and starts the selected duration", async () => {
    vi.mocked(startInterview).mockResolvedValue({
      id: 4, status: "active", duration_minutes: 15, remaining_seconds: 900,
      coverage_target: 70, coverage: 0, interview_readiness: 0, composite_score: 0,
      current_question: "請說明 Python", source_snapshot: { job_title: "Python Engineer", repositories: [{ repository: "octo/demo", branch: "main", commit: "abc" }] },
      unevaluated_capabilities: ["Python"], critical_threshold_met: true, grade: "持續準備", evidence_cards: [],
    });
    render(<InterviewPanel selectedJobId={7} resumeVersionId={3} repositories={["octo/demo"]} />);
    expect(screen.getByText(/固定使用目前職缺/)).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "開始模擬面試" }));
    expect(await screen.findByText("請說明 Python")).toBeInTheDocument();
    expect(screen.getByRole("textbox", { name: "面試回答" })).toHaveAttribute("rows", "10");
    expect(startInterview).toHaveBeenCalledWith(7, 3, 15, ["octo/demo"]);
  });

  it("lets a member start another interview after viewing a completed result", async () => {
    vi.mocked(startInterview).mockResolvedValue({
      id: 5, status: "completed", duration_minutes: 15, remaining_seconds: 800,
      coverage_target: 70, coverage: 70, interview_readiness: 75, composite_score: 72,
      current_question: null, source_snapshot: { job_title: "Python Engineer", repositories: [] },
      unevaluated_capabilities: [], critical_threshold_met: true, grade: "準備充分", evidence_cards: [],
    });
    render(<InterviewPanel selectedJobId={7} resumeVersionId={3} repositories={[]} />);
    fireEvent.click(screen.getByRole("button", { name: /開始模擬面試/ }));
    fireEvent.click(await screen.findByRole("button", { name: "重新進行模擬面試" }));
    expect(screen.getByRole("button", { name: /開始模擬面試/ })).toBeInTheDocument();
  });

  it("does not show the coding task alongside a general interview question", async () => {
    vi.mocked(startInterview).mockResolvedValue({
      id: 55, status: "active", duration_minutes: 15, remaining_seconds: 900,
      coverage_target: 70, coverage: 0, interview_readiness: 0, composite_score: 0,
      current_question: "Explain your design.",
      source_snapshot: {
        job_title: "Python Engineer", repositories: [],
        coding_task: {
          id: "prepare-records-v1", title: "Coding challenge", focus: "Python",
          prompt: "Implement the function.", starter_code: "pass",
        },
      },
      unevaluated_capabilities: ["Python"], critical_threshold_met: false, grade: "pending", evidence_cards: [],
    });
    render(<InterviewPanel selectedJobId={7} resumeVersionId={3} repositories={[]} />);

    fireEvent.click(screen.getByRole("button"));

    expect(await screen.findByText("Explain your design.")).toBeInTheDocument();
    expect(document.querySelector(".coding-task")).toBeNull();
  });
  it("counts down the remaining interview time every second", async () => {
    vi.useFakeTimers();
    vi.mocked(startInterview).mockResolvedValue({
      id: 6, status: "active", duration_minutes: 15, remaining_seconds: 65,
      coverage_target: 70, coverage: 0, interview_readiness: 0, composite_score: 0,
      current_question: "Describe a deployment decision", source_snapshot: { job_title: "Platform Engineer", repositories: [] },
      unevaluated_capabilities: ["Python"], critical_threshold_met: false, grade: "pending", evidence_cards: [],
    });
    render(<InterviewPanel selectedJobId={7} resumeVersionId={3} repositories={[]} />);

    fireEvent.click(screen.getByRole("button", { name: /模擬面試/ }));
    await act(async () => {
      await Promise.resolve();
    });
    expect(screen.getByText("01:05")).toBeInTheDocument();

    await act(async () => {
      vi.advanceTimersByTime(5_000);
    });
    expect(screen.getByText("01:00")).toBeInTheDocument();
    vi.useRealTimers();
  });

  it("synchronizes the interview when the timer reaches zero", async () => {
    vi.useFakeTimers();
    const expiredInterview = {
      id: 7, status: "expired" as const, duration_minutes: 15, remaining_seconds: 0,
      coverage_target: 70, coverage: 0, interview_readiness: 0, composite_score: 0,
      current_question: null, source_snapshot: { job_title: "Platform Engineer", repositories: [] },
      unevaluated_capabilities: ["Python"], critical_threshold_met: false, grade: "pending", evidence_cards: [],
    };
    vi.mocked(startInterview).mockResolvedValue({ ...expiredInterview, status: "active", remaining_seconds: 1, current_question: "Describe a deployment decision" });
    vi.mocked(getInterview).mockResolvedValue(expiredInterview);
    render(<InterviewPanel selectedJobId={7} resumeVersionId={3} repositories={[]} />);

    fireEvent.click(screen.getByRole("button", { name: /模擬面試/ }));
    await act(async () => {
      await Promise.resolve();
    });
    await act(async () => {
      vi.advanceTimersByTime(1_000);
      await Promise.resolve();
    });
    expect(getInterview).toHaveBeenCalledWith(7);
    expect(screen.queryByText(/面試準備度/)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "重新進行模擬面試" })).toBeInTheDocument();
    vi.useRealTimers();
  });
});
