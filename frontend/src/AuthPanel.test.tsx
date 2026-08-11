import { fireEvent, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, test, vi } from "vitest";

import App from "./App";

afterEach(() => {
  vi.unstubAllGlobals();
});

const response = (body: object, status = 200) => ({
  ok: status >= 200 && status < 300,
  status,
  json: async () => body,
});

test("使用者註冊後可立即登入，不需要驗證碼", async () => {
  const fetchMock = vi
    .fn()
    .mockResolvedValueOnce(
      response({
        status: "ok",
        components: [
          { name: "database", status: "ok", detail: null },
          { name: "redis", status: "ok", detail: null },
          { name: "worker", status: "ok", detail: null },
        ],
      }),
    )
    .mockResolvedValueOnce(response({ message: "帳號已建立，現在可以登入" }, 201));
  vi.stubGlobal("fetch", fetchMock);
  render(<App />);
  const user = userEvent.setup();

  await user.click(screen.getByRole("button", { name: "建立帳號" }));
  await user.type(screen.getByLabelText("電子郵件"), "member@example.com");
  await user.type(screen.getByLabelText("密碼"), "Member-password-123");
  fireEvent.submit(screen.getByRole("form", { name: "註冊" }));

  expect(await screen.findByText("帳號已建立，現在可以登入")).toBeInTheDocument();
  expect(fetchMock).toHaveBeenLastCalledWith(
    "/api/v1/auth/register/request",
    expect.objectContaining({ method: "POST", credentials: "include" }),
  );
});

test("擁有者登入後可管理會員與重設會員密碼", async () => {
  const fetchMock = vi
    .fn()
    .mockResolvedValueOnce(
      response({
        status: "ok",
        components: [{ name: "database", status: "ok", detail: null }],
      }),
    )
    .mockResolvedValueOnce(
      response({ email: "owner@example.com", role: "owner", status: "active" }),
    )
    .mockResolvedValueOnce(
      response([
        { id: 1, email: "owner@example.com", role: "owner", status: "active" },
        { id: 2, email: "member@example.com", role: "member", status: "active" },
      ]),
    )
    .mockResolvedValueOnce(
      response({ configured: false, key_fingerprint: null, updated_at: null, last_test_succeeded: null, last_tested_at: null }),
    );
  vi.stubGlobal("fetch", fetchMock);
  render(<App />);
  const user = userEvent.setup();

  await user.type(screen.getByLabelText("電子郵件"), "owner@example.com");
  await user.type(screen.getByLabelText("密碼"), "Owner-password-123");
  await user.click(screen.getByRole("button", { name: "登入" }));

  expect(await screen.findByRole("heading", { name: "系統管理" })).toBeInTheDocument();
  expect(await screen.findByText("member@example.com")).toBeInTheDocument();
  await user.selectOptions(screen.getByLabelText("選擇帳號"), "2");
  expect(screen.getByRole("button", { name: "重設密碼" })).toBeInTheDocument();
  expect(screen.getByRole("button", { name: "撤銷所有工作階段" })).toBeInTheDocument();
  expect(screen.queryByText("履歷正文")).not.toBeInTheDocument();
  expect(screen.queryByText("面試回答")).not.toBeInTheDocument();
});
