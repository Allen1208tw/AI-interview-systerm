import base64
import re
import zipfile
from io import BytesIO

from app.documents.service import DocumentError


def parse_content(
    source_type: str, raw_text: str | None, content_base64: str | None
) -> tuple[str, int]:
    if source_type == "text":
        text = raw_text or ""
        return text, 100
    if not content_base64:
        raise DocumentError(422, "上傳文件缺少內容")
    try:
        payload = base64.b64decode(content_base64, validate=True)
    except ValueError as error:
        raise DocumentError(422, "上傳文件格式不正確") from error
    if source_type == "docx":
        return _parse_docx(payload), 90
    if source_type == "pdf":
        return _parse_pdf(payload), 80
    raise DocumentError(422, "來源類型不受支援")


def _parse_docx(payload: bytes) -> str:
    try:
        with zipfile.ZipFile(BytesIO(payload)) as archive:
            xml = archive.read("word/document.xml").decode("utf-8")
    except (KeyError, UnicodeDecodeError, zipfile.BadZipFile) as error:
        raise DocumentError(422, "DOCX 文件無法解析") from error
    parts = re.findall(r"<w:t[^>]*>(.*?)</w:t>", xml)
    return " ".join(re.sub(r"<[^>]+>", "", part) for part in parts)


def _parse_pdf(payload: bytes) -> str:
    # Keep this dependency-free for the local parser; scanned PDFs become low-confidence.
    chunks = re.findall(rb"\(([^()]*)\)\s*Tj", payload)
    text = " ".join(chunk.decode("utf-8", errors="ignore") for chunk in chunks)
    if not text:
        raise DocumentError(422, "PDF 未找到可讀文字，請改用文字或 DOCX 來源")
    return text
