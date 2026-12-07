"""Teacher export helpers using only saved immutable analysis snapshots.

PDF: ReportLab + installed OS TrueType font for Ukrainian glyphs.
XLSX: XlsxWriter with disabled formula/url auto-detection of user data.
"""
from __future__ import annotations

from html import escape
from io import BytesIO
from pathlib import Path

from .analytics_service import analytics_context, criterion_percent


def _safe(value):
    return escape(str(value) if value is not None else "", quote=False)


def _fmt(value, digits=4):
    try:
        return f"{float(value):.{digits}f}"
    except (TypeError, ValueError):
        return "—"


def pdf_report(analysis):
    """Create a multi-page PDF with ranking chart, table and recommendations."""
    from reportlab.graphics.shapes import Drawing, Rect, String
    from reportlab.lib import colors
    from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
    from reportlab.lib.pagesizes import A4
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont
    from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle, KeepTogether

    font_candidates = [
        Path("C:/Windows/Fonts/arial.ttf"),
        Path("C:/Windows/Fonts/calibri.ttf"),
        Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"),
        Path("/usr/share/fonts/truetype/liberation2/LiberationSans-Regular.ttf"),
    ]
    font_path = next((str(p) for p in font_candidates if p.is_file()), None)
    if not font_path:
        raise RuntimeError("Для українського PDF потрібен системний шрифт Arial або DejaVu Sans.")
    font_name = "CompetencyReportFont"
    if font_name not in pdfmetrics.getRegisteredFontNames():
        pdfmetrics.registerFont(TTFont(font_name, font_path))

    source = analysis.source_snapshot
    result = analysis.result_snapshot
    chart = analytics_context(source, result)
    output = BytesIO()
    doc = SimpleDocTemplate(output, pagesize=A4, rightMargin=38, leftMargin=38,
                            topMargin=45, bottomMargin=45, title="Звіт про оцінювання компетенцій")
    stylesheet = getSampleStyleSheet()
    styles = {
        "title": ParagraphStyle("TitleUA", parent=stylesheet["Title"], fontName=font_name, fontSize=18,
                                leading=23, textColor=colors.HexColor("#17335D"), spaceAfter=12),
        "head": ParagraphStyle("HeadUA", fontName=font_name, fontSize=12, leading=17,
                               textColor=colors.HexColor("#17335D"), spaceBefore=14, spaceAfter=7),
        "body": ParagraphStyle("BodyUA", fontName=font_name, fontSize=9, leading=14, spaceAfter=6),
        "small": ParagraphStyle("SmallUA", fontName=font_name, fontSize=8, leading=11),
        "table": ParagraphStyle("TableUA", fontName=font_name, fontSize=8, leading=11),
    }
    story = [
        Paragraph("Звіт про аналіз компетенцій студентів", styles["title"]),
        Paragraph(f"Аналіз № {analysis.pk} · {analysis.created_at.strftime('%d.%m.%Y %H:%M')}", styles["body"]),
        Paragraph(f"Група: {_safe(source.get('group_name'))}", styles["body"]),
        Paragraph(f"Профіль: {_safe(source.get('profile_name'))} (версія {_safe(source.get('profile_version'))})", styles["body"]),
        Paragraph("Показники AHP", styles["head"]),
        Paragraph("Ваги критеріїв: " + "; ".join(
            f"{_safe(row.get('name'))} — {_fmt(row.get('percent'), 2)}%"
            for row in result.get("weights", [])), styles["body"]),
        Paragraph(f"Коефіцієнт узгодженості CR = {_fmt(result.get('ahp', {}).get('cr'))}. ", styles["body"]),
        Paragraph("Рейтинг TOPSIS та компроміс VIKOR", styles["head"]),
        Paragraph("У TOPSIS більше C — краще; у VIKOR менше Q — краще. Це відносні рейтинги, не абсолютні оцінки знань.", styles["small"]),
    ]
    headers = ["Студент", "C (TOPSIS)", "Місце", "S", "R", "Q (VIKOR)", "Місце", "Індекс, %"]
    rows = [[Paragraph(_safe(h), styles["table"]) for h in headers]]
    for student in chart["ordered"]:
        full = result.get("students", [])[student["index"]]
        values = [student["name"], _fmt(student["topsis"]), str(student["topsis_rank"]),
                  _fmt(full.get("vikor_s")), _fmt(full.get("vikor_r")),
                  _fmt(student["vikor_q"]), str(student["vikor_rank"]),
                  _fmt(full.get("competency_score"), 2)]
        rows.append([Paragraph(_safe(value), styles["table"]) for value in values])
    usable_width = A4[0] - 76
    table = Table(rows, colWidths=[usable_width * f for f in [.22, .13, .06, .11, .11, .14, .09, .14]], repeatRows=1, hAlign="LEFT")
    table.setStyle(TableStyle([
        ("BACKGROUND", (0,0), (-1,0), colors.HexColor("#e9eef8")),
        ("ROWBACKGROUNDS", (0,1), (-1,-1), [colors.white, colors.HexColor("#f8fafe")]),
        ("GRID", (0,0), (-1,-1), 0.35, colors.HexColor("#d9e2f0")),
        ("VALIGN", (0,0), (-1,-1), "MIDDLE"),
        ("LEFTPADDING", (0,0), (-1,-1), 5), ("RIGHTPADDING", (0,0), (-1,-1), 5),
        ("TOPPADDING", (0,0), (-1,-1), 7), ("BOTTOMPADDING", (0,0), (-1,-1), 7),
    ]))
    story.extend([Spacer(1, 8), table,
                  Paragraph("Індекс, % — зважена сума оцінок, нормованих за фіксованими шкалами критеріїв. Не залежить від складу групи, але не засвідчує досягнення всіх цілей.", styles["small"]),
                  Paragraph("Порівняння коефіцієнтів (0–1)", styles["head"])])
    width = usable_width
    n = len(chart["ordered"])
    height = min(265, max(85, n * 40 + 22))
    drawing = Drawing(width, height)
    bar_width = max(80, width - 255)
    # Two horizontal series per student: C and (1-Q) as a visual direction-normalized counterpart.
    for i, student in enumerate(chart["ordered"][:8]):
        y = height - 35 - i * 31
        label = student["name"][:22]
        drawing.add(String(0, y + 2, label, fontName=font_name, fontSize=8))
        drawing.add(Rect(120, y + 7, bar_width * student["topsis_percent"] / 100, 7,
                         strokeColor=None, fillColor=colors.HexColor("#2256b5")))
        drawing.add(Rect(120, y - 3, bar_width * student["vikor_score_percent"] / 100, 7,
                         strokeColor=None, fillColor=colors.HexColor("#0f9d87")))
        drawing.add(String(128 + bar_width, y + 1, f"C={_fmt(student['topsis'])}, Q={_fmt(student['vikor_q'])}",
                           fontName=font_name, fontSize=7))
    story.extend([drawing, Paragraph("Синя смуга — C (TOPSIS); зелена — 1−Q (VIKOR). Значення 1−Q використано тільки для візуалізації.", styles["small"])])
    if n > 8:
        story.append(Paragraph("На графіку показано 8 студентів; таблиця й Excel містять усі результати.", styles["small"]))
    vikor = result.get("vikor", {})
    story.append(Paragraph(f"VIKOR: v = {_fmt(vikor.get('v'), 2)}. Компромісні альтернативи: " +
                           _safe(", ".join(vikor.get("compromise_names", [])) or "не визначено"), styles["body"]))
    story.append(Paragraph("Показники компетенцій: нормована шкала", styles["head"]))
    cr = source.get("criteria", [])
    if cr:
        chart_data = [[Paragraph("Студент", styles["table"])] + [Paragraph(_safe(c.get("name")), styles["table"]) for c in cr]]
        for student in result.get("students", []):
            chart_data.append([Paragraph(_safe(student.get("name")), styles["table"])] + [
                Paragraph(f"{criterion_percent(student.get('scores', [])[j], c):.1f}%", styles["table"])
                for j,c in enumerate(cr)])
        columns = len(cr) + 1
        chart_t = Table(chart_data, colWidths=[usable_width / columns] * columns, repeatRows=1)
        chart_t.setStyle(TableStyle([
            ("BACKGROUND", (0,0), (-1,0), colors.HexColor("#e9eef8")),
            ("ROWBACKGROUNDS", (0,1), (-1,-1), [colors.white, colors.HexColor("#f8fafe")]),
            ("GRID", (0,0), (-1,-1), 0.35, colors.HexColor("#d9e2f0")),
            ("VALIGN", (0,0), (-1,-1), "MIDDLE"),
        ]))
        story.extend([chart_t, Paragraph("Нормалізація використовує зафіксовані межі критеріїв, для витратних показників напрям інвертовано.", styles["small"])])
    story.append(Paragraph("Індивідуальні рекомендації", styles["head"]))
    for student in result.get("students", []):
        paragraphs = [Paragraph(_safe(student.get("name")), styles["head"])]
        recs = student.get("recommendations", [])
        if recs:
            paragraphs.extend(Paragraph("• " + _safe(rec.get("description", "")), styles["body"]) for rec in recs)
        else:
            paragraphs.append(Paragraph(_safe(student.get("target_summary", {}).get("message") or
                                              "Цільові відхилення не виявлені або цілі не задано."), styles["body"]))
        story.append(KeepTogether(paragraphs))
    story.extend([Paragraph("Примітка щодо відтворюваності", styles["head"]),
                  Paragraph("Звіт згенеровано зі збережених первинних оцінок, ваг і результатів. Зміна поточного профілю не впливає на цей документ.", styles["body"])])

    def on_page(canvas, pdf_doc):
        canvas.setFont(font_name, 8)
        canvas.setFillColor(colors.HexColor("#6d7a91"))
        canvas.drawRightString(A4[0] - 38, 26, f"Аналіз №{analysis.pk} · сторінка {pdf_doc.page}")

    doc.build(story, onFirstPage=on_page, onLaterPages=on_page)
    return output.getvalue()


def excel_report(analysis):
    """XLSX workbook: summary, criteria, scores, recommendations + chart."""
    import xlsxwriter

    src, res = analysis.source_snapshot, analysis.result_snapshot
    data = analytics_context(src, res)
    stream = BytesIO()
    wb = xlsxwriter.Workbook(stream, {"in_memory": True, "strings_to_formulas": False, "strings_to_urls": False})
    blue, dark, gray = "#2256B5", "#1C2740", "#68758B"
    title = wb.add_format({"bold": True, "font_size": 16, "font_color": dark})
    header = wb.add_format({"bold": True, "bg_color": blue, "font_color": "white", "border": 0, "text_wrap": True, "valign": "vcenter"})
    label = wb.add_format({"bold": True, "font_color": dark})
    value_fmt = wb.add_format({"num_format": "0.0000"})
    score_fmt = wb.add_format({"num_format": "0.00"})
    wrap = wb.add_format({"text_wrap": True, "valign": "top"})
    note = wb.add_format({"font_color": gray, "italic": True, "text_wrap": True})

    overview = wb.add_worksheet("Підсумок")
    overview.set_column("A:A", 24)
    overview.set_column("B:H", 18)
    overview.set_column("I:U", 12)
    overview.write_string("A1", "Звіт про аналіз компетенцій", title)
    overview.write_string("A3", "Група", label)
    overview.write_string("B3", str(src.get("group_name", "")))
    overview.write_string("A4", "Профіль", label)
    overview.write_string("B4", f"{src.get('profile_name', '')} · v{src.get('profile_version', '')}")
    overview.write_string("A5", "Аналіз №", label)
    overview.write_number("B5", analysis.pk)
    overview.write_string("A6", "Дата", label)
    overview.write_string("B6", analysis.created_at.strftime("%d.%m.%Y %H:%M"))
    overview.write_string("A7", "AHP CR", label)
    overview.write_number("B7", float(res.get("ahp", {}).get("cr", 0)), value_fmt)
    overview.write_string("A8", "VIKOR v", label)
    overview.write_number("B8", float(res.get("vikor", {}).get("v", 0.5)), score_fmt)
    headers = ["Студент", "TOPSIS C", "Місце", "VIKOR S", "VIKOR R", "VIKOR Q", "Місце", "Індекс, %"]
    for col, text in enumerate(headers):
        overview.write_string(10, col, text, header)
    overview.set_row(10, 27)
    for i, entry in enumerate(data["ordered"], 11):
        original = res["students"][entry["index"]]
        overview.write_string(i, 0, entry["name"])
        for col, number in enumerate([original["topsis"], original["topsis_rank"], original["vikor_s"],
                                       original["vikor_r"], original["vikor_q"], original["vikor_rank"]], start=1):
            overview.write_number(i, col, float(number), value_fmt if col in (1,3,4,5) else None)
        if original.get("competency_score") is not None:
            overview.write_number(i, 7, float(original["competency_score"]), score_fmt)
        else:
            overview.write_string(i, 7, "—")
    overview.freeze_panes(11, 1)
    overview.autofilter(10, 0, 10 + len(data["ordered"]), 7)
    overview.write_string(9 + len(data["ordered"]) + 5, 0,
        "TOPSIS: C ↑ · VIKOR: Q ↓ — відносні рейтинги. Індекс — зважена нормована оцінка за шкалами; не гарантує досягнення цілей.", note)
    if data["ordered"]:
        chart = wb.add_chart({"type": "column"})
        chart.add_series({"name": "TOPSIS C", "categories": ["Підсумок", 11, 0, 10 + len(data["ordered"]), 0],
                          "values": ["Підсумок", 11, 1, 10 + len(data["ordered"]), 1],
                          "fill": {"color": blue}})
        chart.set_title({"name": "Близькість до ідеалу TOPSIS"})
        chart.set_y_axis({"min": 0, "max": 1, "name": "C"})
        chart.set_legend({"none": True})
        overview.insert_chart("I3", chart, {"x_scale": 1.4, "y_scale": 1.3})
        vikor_chart = wb.add_chart({"type": "column"})
        vikor_chart.add_series({"name": "VIKOR Q", "categories": ["Підсумок", 11, 0, 10 + len(data["ordered"]), 0],
                                "values": ["Підсумок", 11, 5, 10 + len(data["ordered"]), 5],
                                "fill": {"color": "#0F9D87"}})
        vikor_chart.set_title({"name": "Компроміс VIKOR (менше Q — краще)"})
        vikor_chart.set_y_axis({"min": 0, "max": 1, "name": "Q"})
        vikor_chart.set_legend({"none": True})
        overview.insert_chart("I20", vikor_chart, {"x_scale": 1.4, "y_scale": 1.3})

    criteria_sheet = wb.add_worksheet("Критерії та ваги")
    criteria_sheet.set_column("A:A", 32)
    criteria_sheet.set_column("B:C", 17)
    criteria_sheet.set_column("D:G", 20)
    criteria_headers = ["Критерій", "Одиниця", "Напрям", "Мінімум", "Максимум", "Ціль", "Вага AHP"]
    for j, item in enumerate(criteria_headers): criteria_sheet.write_string(0, j, item, header)
    for i, criterion in enumerate(src.get("criteria", []), 1):
        criteria_sheet.write_string(i, 0, str(criterion.get("name", "")))
        criteria_sheet.write_string(i, 1, str(criterion.get("unit", "")))
        criteria_sheet.write_string(i, 2, "менше — краще" if criterion.get("direction") == "cost" else "більше — краще")
        for j, item in enumerate((criterion.get("minimum"), criterion.get("maximum"), criterion.get("target")), 3):
            if item is not None: criteria_sheet.write_number(i, j, float(item), score_fmt)
        criteria_sheet.write_number(i, 6, float(res.get("weights", [])[i - 1].get("value", 0)), value_fmt)
    criteria_sheet.freeze_panes(1, 1)
    criteria_sheet.autofilter(0, 0, len(src.get("criteria", [])), 6)

    scores = wb.add_worksheet("Вхідні оцінки")
    scores.set_column("A:A", 28)
    scores.set_column("B:K", 22)
    scores.write_string(0, 0, "Студент", header)
    for j, criterion in enumerate(src.get("criteria", []), 1):
        scores.write_string(0, j, f"{criterion.get('name','')} ({criterion.get('unit','')})", header)
    scores.set_row(0, 35)
    for i, student in enumerate(src.get("students", []), 1):
        scores.write_string(i, 0, str(student.get("name", "")))
        for j, value in enumerate(student.get("scores", []), 1):
            scores.write_number(i, j, float(value), score_fmt)
    scores.freeze_panes(1, 1)
    scores.autofilter(0, 0, len(src.get("students", [])), len(src.get("criteria", [])))

    radar_sheet = wb.add_worksheet("Нормовані значення")
    radar_sheet.set_column("A:A", 28)
    radar_sheet.set_column("B:K", 22)
    radar_sheet.write_string(0, 0, "Студент", header)
    for j, criterion in enumerate(src.get("criteria", []), 1):
        radar_sheet.write_string(0, j, str(criterion.get("name", "")), header)
    for i, student in enumerate(data["radar"], 1):
        radar_sheet.write_string(i, 0, student["name"])
        for j, value in enumerate(student["values"], 1):
            radar_sheet.write_number(i, j, value, score_fmt)
    radar_sheet.write_string(len(data["radar"]) + 3, 0,
        "Нормовані показники 0–100%. Для витратних критеріїв застосовано інверсію. Не замінюють TOPSIS/VIKOR.", note)
    radar_sheet.freeze_panes(1, 1)

    recommendations = wb.add_worksheet("Рекомендації")
    recommendations.set_column("A:A", 29)
    recommendations.set_column("B:B", 96)
    recommendations.write_string(0, 0, "Студент", header)
    recommendations.write_string(0, 1, "Рекомендація", header)
    k = 1
    for student in res.get("students", []):
        items = student.get("recommendations", [])
        descriptions = [entry.get("description", "") for entry in items] or [
            student.get("target_summary", {}).get("message", "Відхилень не виявлено або цілі не задано.")]
        for description in descriptions:
            recommendations.write_string(k, 0, str(student.get("name", "")))
            recommendations.write_string(k, 1, str(description), wrap)
            recommendations.set_row(k, min(100, max(30, len(str(description)) // 90 * 18 + 22)))
            k += 1
    recommendations.freeze_panes(1, 1)
    recommendations.autofilter(0, 0, max(1, k - 1), 1)
    wb.close()
    return stream.getvalue()
