import { describe, expect, it } from "vitest";

import { sourceTypeForFilename } from "./upload";

describe("document upload source type", () => {
  it("treats text files as text instead of DOCX", () => {
    expect(sourceTypeForFilename("acceptance-job.txt")).toBe("text");
  });

  it("recognizes PDF and DOCX files", () => {
    expect(sourceTypeForFilename("resume.pdf")).toBe("pdf");
    expect(sourceTypeForFilename("resume.docx")).toBe("docx");
  });
});
