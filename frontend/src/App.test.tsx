import { render, screen } from "@testing-library/react";
import { test, vi } from "vitest";

import App from "./App";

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
