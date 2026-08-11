# mypy: disable-error-code=import-untyped
"""Traditional-Chinese PDF rendering for immutable report snapshots.

This module deliberately receives a saved snapshot, rather than database models or
services.  Rendering a PDF must never re-run analysis, call OpenAI, or fetch a
GitHub repository.
"""

from __future__ import annotations

from collections.abc import Iterable
from io import BytesIO
from typing import Any

from reportlab.lib.pagesizes import A4
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.cidfonts import UnicodeCIDFont
from reportlab.pdfgen.canvas import Canvas

_FONT = "MSung-Light"
_MARGIN = 48
_LINE_HEIGHT = 18


def render_report_pdf(report: dict[str, object]) -> bytes:
    """Render a safe, Chinese PDF from a stored report representation only."""
    snapshot = _mapping(report.get("snapshot"))
    sources = _mapping(snapshot.get("sources"))
    analysis = _mapping(snapshot.get("analysis"))
    interview = _mapping(snapshot.get("interview"))
    buffer = BytesIO()
    pdfmetrics.registerFont(UnicodeCIDFont(_FONT))
    canvas = Canvas(buffer, pagesize=A4, pageCompression=1)
    writer = _Writer(canvas)

    writer.heading("履歷分析與模擬面試報告")
    writer.line(f"建立時間：{_safe_text(report.get('created_at'))}")
    writer.line(f"規則版本：{_safe_text(report.get('rule_version'))}")
    writer.section("固定分析來源")
    resume = _mapping(sources.get("resume"))
    job = _mapping(sources.get("job"))
    writer.line(f"履歷版本：第 {_safe_text(resume.get('version'))} 版")
    writer.line(f"職缺：{_safe_text(job.get('title'))}（第 {_safe_text(job.get('version'))} 版）")
    repositories = _list_of_mappings(sources.get("github_repositories"))
    repository_names = "、".join(_safe_text(item.get("repository")) for item in repositories)
    writer.line("GitHub repository：" + (repository_names or "未納入"))

    scores = _mapping(analysis.get("scores"))
    writer.section("分析結果")
    writer.line(f"整體匹配度：{_safe_text(scores.get('total'))} 分")
    writer.line(f"Python 核心能力：{_safe_text(scores.get('python_core'))} 分")
    writer.line(f"必要技術：{_safe_text(scores.get('required_technology'))} 分")
    writer.line(f"實務經驗：{_safe_text(scores.get('practical_experience'))} 分")
    writer.paragraph("結論：" + _safe_text(analysis.get("conclusion")))
    writer.paragraph("摘要：" + _safe_text(analysis.get("summary")))

    writer.section("必要技術與關鍵門檻")
    for item in _list_of_mappings(analysis.get("critical_requirements")):
        writer.line(f"• {_safe_text(item.get('requirement'))}：{_status_label(item.get('status'))}")

    writer.section("能力證據")
    for item in _list_of_mappings(analysis.get("evidence")):
        # Do not emit source_reference: it may contain a private path.  The source
        # list above keeps only repository names, never paths or original content.
        writer.paragraph(
            f"• {_safe_text(item.get('capability'))}（{_status_label(item.get('status'))}；"
            f"來源：{_safe_text(item.get('source_kind'))}）\n{_safe_text(item.get('summary'))}"
        )

    if interview:
        writer.section("面試題目與回答")
        for card in _list_of_mappings(interview.get("evidence_cards")):
            writer.paragraph(f"能力：{_safe_text(card.get('capability'))}")
            writer.paragraph(f"問題：{_safe_text(card.get('question'))}")
            writer.paragraph(f"回答：{_safe_text(card.get('answer_excerpt'))}")
            writer.line(f"評分：{_safe_text(card.get('score'))}/4")
        coding_result = _mapping(interview.get("coding_result"))
        if coding_result:
            writer.section("Coding task result")
            writer.line(f"Status: {_safe_text(coding_result.get('status'))}")
            summary = _mapping(coding_result.get("test_summary"))
            if summary:
                passed = _safe_text(summary.get("passed"))
                total = _safe_text(summary.get("total"))
                writer.line(
                    f"Tests passed: {passed} / {total}"
                )
        writer.section("模擬面試")
        writer.line(f"題目涵蓋率：{_safe_text(interview.get('coverage'))}%")
        writer.line(f"回答深度：{_safe_text(interview.get('answer_depth'))} 分")

    writer.section("優先改善方向")
    for suggestion in _string_list(analysis.get("suggestions"))[:3]:
        writer.paragraph("• " + _safe_text(suggestion))
    writer.section("報告限制")
    for limitation in _string_list(snapshot.get("limitations")):
        writer.paragraph("• " + _safe_text(limitation))
    writer.paragraph("本報告依建立當下保存的資料產生，未重新呼叫 AI 或讀取 GitHub 原始內容。")
    canvas.save()
    return buffer.getvalue()


def render_comparison_pdf(comparison: dict[str, object]) -> bytes:
    """Render the saved current/previous report projection without live data access."""
    current = _mapping(comparison.get("current"))
    previous = _mapping(comparison.get("previous"))
    changes = _mapping(comparison.get("changes"))
    buffer = BytesIO()
    pdfmetrics.registerFont(UnicodeCIDFont(_FONT))
    canvas = Canvas(buffer, pagesize=A4, pageCompression=1)
    writer = _Writer(canvas)
    writer.heading("Report comparison")
    writer.line(f"Current report: {_safe_text(current.get('id'))}")
    writer.line(f"Previous report: {_safe_text(previous.get('id'))}")
    writer.section("Score changes")
    for name, value in _mapping(changes.get("scores")).items():
        change = _mapping(value)
        previous_value = _safe_text(change.get("previous"))
        current_value = _safe_text(change.get("current"))
        delta = _safe_text(change.get("delta"))
        writer.line(
            f"{name}: {previous_value} -> {current_value} (delta {delta})"
        )
    writer.section("Critical requirement changes")
    for item in _list_of_mappings(changes.get("critical_requirements")):
        previous_value = _safe_text(item.get("previous"))
        current_value = _safe_text(item.get("current"))
        writer.line(
            f"{_safe_text(item.get('name'))}: {previous_value} -> {current_value}"
        )
    writer.section("Evidence changes")
    for item in _list_of_mappings(changes.get("evidence")):
        previous_value = _safe_text(item.get("previous"))
        current_value = _safe_text(item.get("current"))
        writer.line(
            f"{_safe_text(item.get('name'))}: {previous_value} -> {current_value}"
        )
    writer.section("Interview changes")
    for name, value in _mapping(changes.get("interview")).items():
        change = _mapping(value)
        previous_value = _safe_text(change.get("previous"))
        current_value = _safe_text(change.get("current"))
        delta = _safe_text(change.get("delta"))
        writer.line(
            f"{name}: {previous_value} -> {current_value} (delta {delta})"
        )
    canvas.save()
    return buffer.getvalue()


class _Writer:
    def __init__(self, canvas: Canvas) -> None:
        self.canvas = canvas
        self.width, self.height = A4
        self.y = self.height - _MARGIN

    def heading(self, value: str) -> None:
        self._ensure(32)
        self.canvas.setFont(_FONT, 18)
        self.canvas.drawString(_MARGIN, self.y, value)
        self.y -= 30

    def section(self, value: str) -> None:
        self._ensure(26)
        self.canvas.setFont(_FONT, 13)
        self.canvas.drawString(_MARGIN, self.y, value)
        self.y -= 22

    def line(self, value: str) -> None:
        self.paragraph(value)

    def paragraph(self, value: str) -> None:
        self.canvas.setFont(_FONT, 10)
        for line in _wrap(value, 48):
            self._ensure(_LINE_HEIGHT)
            self.canvas.drawString(_MARGIN, self.y, line)
            self.y -= _LINE_HEIGHT
        self.y -= 3

    def _ensure(self, needed: int) -> None:
        if self.y - needed >= _MARGIN:
            return
        self.canvas.showPage()
        self.y = self.height - _MARGIN


def _wrap(value: str, width: int) -> Iterable[str]:
    for raw_line in value.splitlines() or [""]:
        while len(raw_line) > width:
            yield raw_line[:width]
            raw_line = raw_line[width:]
        yield raw_line


def _mapping(value: object) -> dict[str, object]:
    return value if isinstance(value, dict) else {}


def _list_of_mappings(value: object) -> list[dict[str, object]]:
    return [item for item in value if isinstance(item, dict)] if isinstance(value, list) else []


def _string_list(value: object) -> list[str]:
    return [item for item in value if isinstance(item, str)] if isinstance(value, list) else []


def _safe_text(value: Any) -> str:
    """Keep rendering deterministic and avoid accidentally serialising rich objects."""
    return str(value) if value is not None else "未保留"


def _status_label(value: object) -> str:
    return "已達成" if value == 100 else "部分達成" if value == 50 else "尚無足夠證據"
