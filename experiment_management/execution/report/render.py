"""Рисунки (matplotlib) и PDF (reportlab) отчёта.

Шрифт DejaVu Sans из matplotlib (кириллица). Рисунок, который построить нельзя
(одна метка, пустая группа), заменяется сообщением в отчёте.
"""

from __future__ import annotations

import math
import os
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

# A4 альбомная: в таблицах метрик много столбцов.
PAGE = (842.0, 595.0)
PAGE_WIDTH = PAGE[0]
MARGIN = 36.0
_FONT = "DejaVuSans"
_FONT_BOLD = "DejaVuSans-Bold"
_fonts_registered = False


def _register_fonts() -> None:
    global _fonts_registered
    if _fonts_registered:
        return
    import matplotlib
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont

    folder = Path(matplotlib.__file__).parent / "mpl-data" / "fonts" / "ttf"
    pdfmetrics.registerFont(TTFont(_FONT, str(folder / "DejaVuSans.ttf")))
    pdfmetrics.registerFont(TTFont(_FONT_BOLD, str(folder / "DejaVuSans-Bold.ttf")))
    _fonts_registered = True


def fmt(value: Any) -> str:
    if value is None:
        return "—"
    if isinstance(value, float):
        if math.isnan(value):
            return "—"
        if math.isinf(value):
            return "∞" if value > 0 else "−∞"
        return f"{value:.4g}"
    return str(value)


class Document:
    """Последовательность блоков PDF; ``save`` пишет файл через временный и заменяет старый."""

    def __init__(self, path: Path, figures: Path) -> None:
        _register_fonts()
        from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet

        self.path = path
        self.figures = figures
        self.story: list[Any] = []
        base = getSampleStyleSheet()
        self.styles = {
            "title": ParagraphStyle("t", parent=base["Title"], fontName=_FONT_BOLD, fontSize=15),
            "h1": ParagraphStyle("h1", parent=base["Heading2"], fontName=_FONT_BOLD, fontSize=12),
            "h2": ParagraphStyle("h2", parent=base["Heading3"], fontName=_FONT_BOLD, fontSize=10),
            "body": ParagraphStyle("b", parent=base["BodyText"], fontName=_FONT, fontSize=8, leading=10),
            "mark": ParagraphStyle("m", parent=base["BodyText"], fontName=_FONT_BOLD, fontSize=10, textColor="#b00020"),
            "note": ParagraphStyle("n", parent=base["BodyText"], fontName=_FONT, fontSize=8, textColor="#8a5a00"),
            "cell": ParagraphStyle("c", parent=base["BodyText"], fontName=_FONT, fontSize=6, leading=7),
        }

    @staticmethod
    def _escape(text: str) -> str:
        return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")

    def text(self, text: str, style: str = "body") -> None:
        from reportlab.platypus import Paragraph, Spacer

        self.story.append(Paragraph(self._escape(text).replace("\n", "<br/>"), self.styles[style]))
        self.story.append(Spacer(1, 3))

    def message(self, text: str) -> None:
        self.text(f"⚠ {text}", "note")

    def table(self, frame: pd.DataFrame, columns: list[str] | None = None) -> None:
        from reportlab.lib import colors
        from reportlab.platypus import Paragraph, Spacer, Table, TableStyle

        if frame is None or not len(frame):
            self.message("таблица пуста")
            return
        columns = [c for c in (columns or list(frame.columns)) if c in frame.columns]
        cell = self.styles["cell"]
        data = [[Paragraph(self._escape(str(c)), cell) for c in columns]]
        for _, row in frame[columns].iterrows():
            data.append([Paragraph(self._escape(fmt(v)), cell) for v in row.tolist()])
        width = PAGE_WIDTH - 2 * MARGIN
        table = Table(data, repeatRows=1, colWidths=[width / len(columns)] * len(columns))
        table.setStyle(
            TableStyle(
                [
                    ("LEFTPADDING", (0, 0), (-1, -1), 1.5),
                    ("RIGHTPADDING", (0, 0), (-1, -1), 1.5),
                    ("GRID", (0, 0), (-1, -1), 0.25, colors.grey),
                    ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#eeeeee")),
                    ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ]
            )
        )
        self.story.append(table)
        self.story.append(Spacer(1, 6))

    def image(self, path: Path | None, width_cm: float = 12) -> None:
        from reportlab.lib.units import cm
        from reportlab.platypus import Image

        if path is None:
            return
        image = Image(str(path))
        ratio = image.imageHeight / image.imageWidth
        image.drawWidth = width_cm * cm
        image.drawHeight = width_cm * cm * ratio
        self.story.append(image)

    def save(self) -> None:
        from reportlab.platypus import SimpleDocTemplate

        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_name(self.path.name + ".tmp")
        SimpleDocTemplate(str(tmp), pagesize=PAGE, leftMargin=MARGIN, rightMargin=MARGIN,
                          topMargin=MARGIN, bottomMargin=MARGIN).build(self.story)
        os.replace(tmp, self.path)


# ---------------------------------------------------------------------------
# Рисунки


def _figure():
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    return plt


def _save(fig, path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path, dpi=110, bbox_inches="tight")
    _figure().close(fig)
    return path


def roc_plot(curves: list[tuple[str, np.ndarray, np.ndarray]], path: Path) -> tuple[Path | None, str | None]:
    from sklearn.metrics import roc_curve

    usable = [(name, y, s) for name, y, s in curves if len(np.unique(y)) == 2]
    if not usable:
        return None, "ROC-кривая не построена: в группе один класс или нет снимков"
    plt = _figure()
    fig, ax = plt.subplots(figsize=(4, 4))
    for name, y, s in usable:
        fpr, tpr, _ = roc_curve(y, s)
        ax.plot(fpr, tpr, linewidth=1, label=name)
    ax.plot([0, 1], [0, 1], color="grey", linewidth=0.5, linestyle="--")
    ax.set_xlabel("1 − специфичность")
    ax.set_ylabel("чувствительность")
    if len(usable) <= 12:
        ax.legend(fontsize=6)
    return _save(fig, path), None


def pr_plot(curves: list[tuple[str, np.ndarray, np.ndarray]], path: Path) -> tuple[Path | None, str | None]:
    from sklearn.metrics import precision_recall_curve

    usable = [(name, y, s) for name, y, s in curves if np.sum(y == 1) > 0]
    if not usable:
        return None, "кривая «точность–полнота» не построена: нет положительных снимков"
    plt = _figure()
    fig, ax = plt.subplots(figsize=(4, 4))
    for name, y, s in usable:
        precision, recall, _ = precision_recall_curve(y, s)
        ax.plot(recall, precision, linewidth=1, label=name)
    ax.set_xlabel("полнота")
    ax.set_ylabel("точность")
    if len(usable) <= 12:
        ax.legend(fontsize=6)
    return _save(fig, path), None


def confusion_plot(tp: int, fp: int, tn: int, fn: int, title: str, path: Path) -> Path:
    plt = _figure()
    fig, ax = plt.subplots(figsize=(3, 3))
    matrix = np.array([[tn, fp], [fn, tp]])
    ax.imshow(matrix, cmap="Blues")
    for (i, j), value in np.ndenumerate(matrix):
        ax.text(j, i, str(value), ha="center", va="center")
    ax.set_xticks([0, 1], ["0", "1"])
    ax.set_yticks([0, 1], ["0", "1"])
    ax.set_xlabel("предсказано")
    ax.set_ylabel("метка")
    ax.set_title(title, fontsize=8)
    return _save(fig, path)


def logit_histogram(labels: np.ndarray, logits: np.ndarray, threshold: float | None, title: str, path: Path) -> tuple[Path | None, str | None]:
    if len(logits) == 0:
        return None, "гистограмма logit не построена: нет снимков"
    plt = _figure()
    fig, ax = plt.subplots(figsize=(4, 3))
    finite = logits[np.isfinite(logits)]
    low, high = (float(finite.min()), float(finite.max())) if len(finite) else (-1.0, 1.0)
    if low == high:
        low, high = low - 0.5, high + 0.5
    bins = np.linspace(low, high, 31)
    for label, color in ((0, "#1f77b4"), (1, "#d62728")):
        ax.hist(logits[labels == label], bins=bins, alpha=0.6, color=color, label=f"класс {label}")
    if threshold is not None and math.isfinite(threshold):
        ax.axvline(threshold, color="black", linewidth=1, linestyle="--", label="порог")
    ax.set_xlabel("logit")
    ax.set_title(title, fontsize=8)
    ax.legend(fontsize=6)
    message = "все logit одинаковы" if len(np.unique(finite)) == 1 else None
    return _save(fig, path), message


def forest_plot(rows: pd.DataFrame, value: str, low: str, high: str, label: str, title: str, path: Path) -> tuple[Path | None, str | None]:
    usable = rows[rows[value].notna()]
    if not len(usable):
        return None, "forest plot не построен: значения не определены"
    plt = _figure()
    fig, ax = plt.subplots(figsize=(5, 0.3 * len(usable) + 1))
    y = np.arange(len(usable))[::-1]
    values = usable[value].astype(float).to_numpy()
    lows = usable[low].astype(float).fillna(usable[value]).to_numpy() if low in usable else values
    highs = usable[high].astype(float).fillna(usable[value]).to_numpy() if high in usable else values
    ax.errorbar(values, y, xerr=[values - lows, highs - values], fmt="o", markersize=3, capsize=2)
    ax.set_yticks(y, usable[label].astype(str).tolist(), fontsize=6)
    ax.set_title(title, fontsize=8)
    return _save(fig, path), None
