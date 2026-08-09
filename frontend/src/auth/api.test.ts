import { expect, test, vi } from "vitest";

import { apiRequest } from "./api";

test("formats structured validation errors for the user", async () => {
  vi.stubGlobal(
    "fetch",
    vi.fn().mockResolvedValue({
      ok: false,
      json: async () => ({ detail: [{ msg: "value is not a valid email address" }] }),
    }),
  );

  await expect(apiRequest("/api/v1/auth/register/request")).rejects.toThrow(
    "value is not a valid email address",
  );

  vi.unstubAllGlobals();
});
