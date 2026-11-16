import base64
import re
import zipfile
from io import BytesIO

from app.documents.service import DocumentError

MAX_UPLOAD_BYTES = 8 * 1024 * 1024
MAX_EXTRACTED_TEXT_CHARS = 200_000
MAX_DOCX_XML_BYTES = 4 * 1024 * 1024


def _bounded_text(text: str) -> str:
    if len(text) > MAX_EXTRACTED_TEXT_CHARS:
        raise DocumentError(413, "文件解析後文字超過 200,000 字元")
    return text


def parse_content(
    source_type: str, raw_text: str | None, content_base64: str | None
) -> tuple[str, int]:
    if source_type == "text":
        text = _bounded_text(raw_text or "")
        return text, 100
    if not content_base64:
        raise DocumentError(422, "上傳文件缺少內容")
    try:
        payload = base64.b64decode(content_base64, validate=True)
    except ValueError as error:
        raise DocumentError(422, "上傳文件格式不正確") from error
    if len(payload) > MAX_UPLOAD_BYTES:
        raise DocumentError(413, "上傳文件不可超過 8 MB")
    if source_type == "docx":
        return _parse_docx(payload), 90
    if source_type == "pdf":
        return _parse_pdf(payload), 80
    raise DocumentError(422, "來源類型不受支援")


def _parse_docx(payload: bytes) -> str:
    try:
        with zipfile.ZipFile(BytesIO(payload)) as archive:
            info = archive.getinfo("word/document.xml")
            if info.file_size > MAX_DOCX_XML_BYTES:
                raise DocumentError(413, "DOCX 解壓內容過大")
            with archive.open(info) as source:
                xml_bytes = source.read(MAX_DOCX_XML_BYTES + 1)
            if len(xml_bytes) > MAX_DOCX_XML_BYTES:
                raise DocumentError(413, "DOCX 解壓內容過大")
            xml = xml_bytes.decode("utf-8")
    except DocumentError:
        raise
    except (KeyError, UnicodeDecodeError, zipfile.BadZipFile) as error:
        raise DocumentError(422, "DOCX 文件無法解析") from error
    parts = re.findall(r"<w:t[^>]*>(.*?)</w:t>", xml)
    return _bounded_text(" ".join(re.sub(r"<[^>]+>", "", part) for part in parts))


def _parse_pdf(payload: bytes) -> str:
    # Keep this dependency-free for the local parser; scanned PDFs become low-confidence.
    chunks = re.findall(rb"\(([^()]*)\)\s*Tj", payload)
    text = " ".join(chunk.decode("utf-8", errors="ignore") for chunk in chunks)
    if not text:
        raise DocumentError(422, "PDF 未找到可讀文字，請改用文字或 DOCX 來源")
    return _bounded_text(text)
