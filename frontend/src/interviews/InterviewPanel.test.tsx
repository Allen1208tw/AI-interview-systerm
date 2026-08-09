import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import { startInterview } from "./api";
import { InterviewPanel } from "./InterviewPanel";

vi.mock("./api", () => ({
  startInterview: vi.fn(),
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
    expect(startInterview).toHaveBeenCalledWith(7, 3, 15, ["octo/demo"]);
  });
});
