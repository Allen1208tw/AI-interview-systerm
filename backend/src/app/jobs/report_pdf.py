# mypy: disable-error-code=import-untyped
"""PDF for a saved initial job analysis; it never re-runs AI or GitHub reads."""

from __future__ import annotations

from io import BytesIO
from typing import Any

from reportlab.lib.pagesizes import A4
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.cidfonts import UnicodeCIDFont
from reportlab.pdfgen.canvas import Canvas


def render_initial_analysis_pdf(snapshot: dict[str, Any]) -> bytes:
    """Render the immutable sources and results selected by the member."""
    pdfmetrics.registerFont(UnicodeCIDFont("MSung-Light"))
    output = BytesIO()
    canvas = Canvas(output, pagesize=A4, pageCompression=1)
    writer = _Writer(canvas)
    writer.heading("履歷職缺分析報告")
    writer.line(f"分析版本：第 {snapshot['analysis_version']} 版")
    writer.line(f"履歷版本：第 {snapshot['resume_version']} 版")
    writer.line(f"職缺：{snapshot['job_title']}")
    writer.section("分析結果")
    writer.line(f"初步匹配分數：{snapshot['score']}%")
    writer.paragraph("符合技能：" + "、".join(snapshot["matched_terms"]) or "符合技能：未辨識")
    writer.paragraph("待補強技能：" + "、".join(snapshot["missing_terms"]) or "待補強技能：未辨識")
    writer.section("履歷內容")
    writer.paragraph(snapshot["resume_text"] or "此履歷版本沒有可匯出的文字內容。")
    writer.section("GitHub 分析來源")
    repositories = snapshot["repositories"]
    if repositories:
        for repository in repositories:
            writer.line(f"• {repository}")
    else:
        writer.line("本次分析沒有納入 GitHub repository。")
    interview = snapshot.get("interview")
    if interview:
        writer.section(f"模擬面試結果（第 {interview['version']} 版）")
        writer.line(f"狀態：{interview['status']}；作答數：{len(interview['cards'])}")
        for card in interview["cards"]:
            writer.paragraph(f"問題：{card['question']}")
            writer.paragraph(f"回答：{card['answer']}")
            writer.line(f"評分：{card['score']}/4")
        coding = interview.get("coding_result")
        if coding:
            writer.section("程式題結果")
            writer.line(f"狀態：{coding.get('status', 'unknown')}")
            summary = coding.get("test_summary") or {}
            if summary:
                writer.line(f"測試通過：{summary.get('passed', 0)} / {summary.get('total', 0)}")
    canvas.save()
    return output.getvalue()


class _Writer:
    def __init__(self, canvas: Canvas) -> None:
        self.canvas, self.y = canvas, 795

    def _new_page(self) -> None:
        self.canvas.showPage()
        self.canvas.setFont("MSung-Light", 11)
        self.y = 795

    def line(self, text: str) -> None:
        if self.y < 55:
            self._new_page()
        self.canvas.setFont("MSung-Light", 11)
        self.canvas.drawString(48, self.y, str(text)[:120])
        self.y -= 18

    def heading(self, text: str) -> None:
        if self.y < 70:
            self._new_page()
        self.canvas.setFont("MSung-Light", 18)
        self.canvas.drawString(48, self.y, text)
        self.y -= 30

    def section(self, text: str) -> None:
        if self.y < 70:
            self._new_page()
        self.canvas.setFont("MSung-Light", 14)
        self.canvas.drawString(48, self.y, text)
        self.y -= 22

    def paragraph(self, text: str) -> None:
        value = str(text).replace("\r", "").replace("\n", " ")
        while value:
            self.line(value[:70])
            value = value[70:]
