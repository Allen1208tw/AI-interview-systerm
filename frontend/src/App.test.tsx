import { render, screen } from "@testing-library/react";
import { afterEach, test, vi } from "vitest";

import App from "./App";

afterEach(() => {
  vi.unstubAllGlobals();
});

test("檢查完成前顯示載入狀態", () => {
  vi.stubGlobal("fetch", vi.fn(() => new Promise(() => undefined)));
  render(<App />);
  expect(screen.getByText("正在檢查系統狀態")).toBeInTheDocument();
});

test("顯示每個服務的健康狀態", async () => {
  vi.stubGlobal(
    "fetch",
    vi.fn().mockResolvedValue({
      ok: true,
      json: async () => ({
        status: "ok",
        components: [
          { name: "database", status: "ok", detail: null },
          { name: "redis", status: "ok", detail: null },
          { name: "worker", status: "ok", detail: null },
        ],
      }),
    }),
  );
  render(<App />);
  expect(await screen.findByText("系統可以使用")).toBeInTheDocument();
  expect(screen.getByText("資料庫：正常")).toBeInTheDocument();
  expect(screen.getByText("背景工作：正常")).toBeInTheDocument();
});

test("接受 503 健康回應並顯示設定異常", async () => {
  vi.stubGlobal(
    "fetch",
    vi.fn().mockResolvedValue({
      ok: false,
      status: 503,
      json: async () => ({
        status: "degraded",
        components: [{ name: "configuration", status: "error", detail: "ValidationError" }],
      }),
    }),
  );
  render(<App />);
  expect(await screen.findByText("部分服務暫時無法使用")).toBeInTheDocument();
  expect(screen.getByText("系統設定：異常")).toBeInTheDocument();
});

test("API 無法連線時顯示錯誤", async () => {
  vi.stubGlobal("fetch", vi.fn().mockRejectedValue(new Error("offline")));
  render(<App />);
  expect(await screen.findByText("無法連線到伺服器")).toBeInTheDocument();
});
