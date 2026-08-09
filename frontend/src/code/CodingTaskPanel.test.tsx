import { act, fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import { runCode } from "./api";
import { CodingTaskPanel } from "./CodingTaskPanel";

vi.mock("./api", () => ({ runCode: vi.fn() }));

describe("CodingTaskPanel", () => {
  it("lets a member run the job-grounded starter code and read its output", async () => {
    vi.mocked(runCode).mockResolvedValue({
      status: "test_failed", stdout: "", stderr: "", test_summary: { passed: 2, total: 4 },
      test_cases: [{ name: "保留結構正確的紀錄", kind: "public", passed: true }, { name: "隱藏規則", kind: "hidden", passed: false }],
    });
    render(<CodingTaskPanel task={{ id: "prepare-records-v1", title: "Platform API Engineer implementation", focus: "FastAPI", prompt: "Build a validation helper.", starter_code: "print('ok')" }} />);

    expect(screen.getByText("Build a validation helper.")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Run code" }));

    expect(await screen.findByText("測資結果：2 / 4 通過")).toBeInTheDocument();
    expect(screen.getByText(/隱藏測資：隱藏規則 — 未通過/)).toBeInTheDocument();
    expect(runCode).toHaveBeenCalledWith("print('ok')", "prepare-records-v1");
  });

  it("warns at one minute and permits exactly one final execution after time expires", async () => {
    vi.useFakeTimers();
    vi.mocked(runCode).mockResolvedValue({ status: "completed", stdout: "", stderr: "" });
    render(<CodingTaskPanel task={{ id: "prepare-records-v1", title: "Task", focus: "Python", prompt: "Prompt", starter_code: "pass" }} />);

    await act(async () => { vi.advanceTimersByTime(240_000); });
    expect(screen.getByText("01:00")).toBeInTheDocument();
    expect(screen.getByText("剩下一分鐘，請準備完成作答。")).toBeInTheDocument();
    await act(async () => { vi.advanceTimersByTime(60_000); });
    const finalRun = screen.getByRole("button", { name: "最後一次執行" });
    fireEvent.click(finalRun);
    await act(async () => { await Promise.resolve(); });
    expect(finalRun).toBeDisabled();
    vi.useRealTimers();
  });
});
