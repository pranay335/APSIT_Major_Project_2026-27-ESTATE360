"""Quotation PDF. Every number comes from the quotation record — nothing here
(and no LLM) computes or invents a price. Amounts print as "Rs." because the
built-in PDF fonts have no rupee sign."""
from datetime import datetime
from io import BytesIO

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

COMPANY = "Vastu Realty"


def inr(amount: float) -> str:
    """Indian digit grouping: 7500000 -> 75,00,000."""
    n = int(round(amount))
    sign = "-" if n < 0 else ""
    s = str(abs(n))
    if len(s) <= 3:
        return sign + s
    head, tail = s[:-3], s[-3:]
    parts = []
    while len(head) > 2:
        parts.insert(0, head[-2:])
        head = head[:-2]
    if head:
        parts.insert(0, head)
    return sign + ",".join(parts) + "," + tail


def rs(amount: float) -> str:
    return f"Rs. {inr(amount)}"


def build_quotation_pdf(
    *,
    quotation_no: str,
    version: int,
    issued_on: datetime,
    valid_until: datetime,
    lead_name: str,
    project_name: str | None,
    project_location: str | None,
    unit: dict,
    base_price: float,
    discount_pct: float,
    discount_amount: float,
    charges: dict,
    total: float,
    note: str | None = None,
) -> bytes:
    buf = BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=20 * mm, rightMargin=20 * mm, topMargin=18 * mm, bottomMargin=18 * mm,
                            title=f"Quotation {quotation_no}", author=COMPANY)
    base = getSampleStyleSheet()
    h1 = ParagraphStyle("h1", parent=base["Heading1"], fontSize=20, spaceAfter=2, textColor=colors.HexColor("#111827"))
    muted = ParagraphStyle("muted", parent=base["Normal"], fontSize=9, textColor=colors.HexColor("#6B7280"))
    body = ParagraphStyle("body", parent=base["Normal"], fontSize=10, leading=14)
    h2 = ParagraphStyle("h2", parent=base["Heading3"], fontSize=11, spaceBefore=10, spaceAfter=4)

    def kv_table(rows, widths):
        t = Table(rows, colWidths=widths)
        t.setStyle(TableStyle([
            ("FONTSIZE", (0, 0), (-1, -1), 10), ("TEXTCOLOR", (0, 0), (0, -1), colors.HexColor("#6B7280")),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 3), ("TOPPADDING", (0, 0), (-1, -1), 3), ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ]))
        return t

    place = ", ".join(x for x in (project_name, project_location) if x) or "—"
    tower = f"Tower {unit['tower']}, " if unit.get("tower") else ""
    floor = f"Floor {unit['floor']}, " if unit.get("floor") is not None else ""
    story = [
        Paragraph(COMPANY, h1),
        Paragraph("Price quotation", muted),
        Spacer(1, 6 * mm),
        kv_table(
            [["Quotation no.", f"{quotation_no} (version {version})"], ["Issued on", f"{issued_on:%d %b %Y}"],
             ["Valid until", f"{valid_until:%d %b %Y}"], ["Prepared for", lead_name]],
            [38 * mm, 120 * mm],
        ),
        Paragraph("The home", h2),
        kv_table(
            [["Project", place], ["Unit", f"{tower}{floor}Unit {unit.get('unit_number', '—')}"],
             ["Configuration", str(unit.get("configuration", "—"))], ["Carpet area", f"{unit.get('carpet_area', '—')} sq ft"]]
            + ([["Facing", unit["facing"]]] if unit.get("facing") else []),
            [38 * mm, 120 * mm],
        ),
        Paragraph("Price breakdown", h2),
    ]

    rows = [["Item", "Amount"], ["Base price", rs(base_price)]]
    if discount_pct:
        rows.append([f"Discount ({discount_pct:g}%)", f"- {rs(discount_amount)}"])
    labels = {"gst": "GST", "registration": "Registration", "parking": "Parking", "amenity": "Amenities"}
    for key, label in labels.items():
        if charges.get(key):
            rows.append([label, rs(charges[key])])
    rows.append(["Total payable", rs(total)])
    t = Table(rows, colWidths=[110 * mm, 48 * mm])
    t.setStyle(TableStyle([
        ("FONTSIZE", (0, 0), (-1, -1), 10), ("ALIGN", (1, 0), (1, -1), "RIGHT"),
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#F3F4F6")), ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
        ("FONTNAME", (0, -1), (-1, -1), "Helvetica-Bold"), ("LINEABOVE", (0, -1), (-1, -1), 0.8, colors.HexColor("#111827")),
        ("LINEBELOW", (0, 0), (-1, -2), 0.25, colors.HexColor("#E5E7EB")),
        ("TOPPADDING", (0, 0), (-1, -1), 5), ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
    ]))
    story.append(t)

    if note:
        story += [Paragraph("Note", h2), Paragraph(note, body)]
    story += [
        Spacer(1, 8 * mm),
        Paragraph(
            "Taxes and registration charges shown are estimates and may change with the applicable rates at the time of "
            "booking. This quotation is not a booking. Prices and availability are subject to confirmation.", muted),
    ]
    doc.build(story)
    return buf.getvalue()
