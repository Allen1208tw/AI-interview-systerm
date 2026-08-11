import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, expect, test, vi } from "vitest";

import { AdminPanel } from "./AdminPanel";

function jsonResponse(body: unknown, status = 200) {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

const noKey = {
  configured: false,
  key_fingerprint: null,
  updated_at: null,
  last_test_succeeded: null,
  last_tested_at: null,
};

afterEach(() => {
  vi.unstubAllGlobals();
});

test("shows an actionable key-status error instead of pretending no key is configured", async () => {
  vi.stubGlobal("fetch", vi.fn()
    .mockResolvedValueOnce(jsonResponse([]))
    .mockResolvedValueOnce(jsonResponse({ detail: "服務暫時無法使用" }, 503)));

  render(<AdminPanel onSessionRevoked={() => undefined} />);

  expect(await screen.findByText(/無法讀取共用 Key 狀態：服務暫時無法使用/)).toBeInTheDocument();
  expect(screen.getByRole("button", { name: "重新讀取" })).toBeInTheDocument();
  expect(screen.getByRole("button", { name: "刪除共用 Key" })).toBeDisabled();
});

test("save refreshes the Key state and exposes the delete action", async () => {
  const user = userEvent.setup();
  const fetchMock = vi.fn()
    .mockResolvedValueOnce(jsonResponse([]))
    .mockResolvedValueOnce(jsonResponse(noKey))
    .mockResolvedValueOnce(jsonResponse([]))
    .mockResolvedValueOnce(jsonResponse({
      configured: true,
      key_fingerprint: "sha256:1234567890ab",
      updated_at: "2026-08-10T00:00:00",
      last_test_succeeded: true,
      last_tested_at: "2026-08-10T00:00:00",
    }));
  vi.stubGlobal("fetch", fetchMock);

  render(<AdminPanel onSessionRevoked={() => undefined} />);
  const form = await screen.findByRole("form", { name: "設定共用 OpenAI API Key" });
  await user.type(within(form).getByLabelText("OpenAI API Key"), "sk-test-key");
  await user.type(within(form).getByLabelText("目前密碼"), "owner-password");
  await user.click(within(form).getByRole("button", { name: "驗證並儲存" }));

  expect(await screen.findByText("OpenAI API Key 已安全儲存。")).toBeInTheDocument();
  expect(screen.getByRole("button", { name: "刪除共用 Key" })).toBeEnabled();
  await waitFor(() => expect(fetchMock).toHaveBeenCalledWith(
    "/api/v1/admin/openai-key",
    expect.objectContaining({ method: "PUT" }),
  ));
});
