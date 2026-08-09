export type UploadSourceType = "text" | "pdf" | "docx";

export function sourceTypeForFilename(filename: string): UploadSourceType {
  const lower = filename.toLowerCase();
  if (lower.endsWith(".pdf")) return "pdf";
  if (lower.endsWith(".docx")) return "docx";
  return "text";
}
