"""Quotation PDF — a one-page branded template. Every number comes from the quotation record; nothing here
(and no LLM) computes or invents a price. Amounts print as "Rs." because the built-in PDF fonts have no rupee sign.

Layout: brand band with the company and contact → title and reference boxes → "Prepared for" → the home
(project, tower, floor, unit/room number, area, RERA) → price breakdown with a highlighted total, the amount in
words and the booking amount → terms → a footer with page number."""
from datetime import datetime
from io import BytesIO

from reportlab.lib import colors
from reportlab.lib.enums import TA_RIGHT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import KeepTogether, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

COMPANY = "Vastu Realty"

BRAND = colors.HexColor("#4F46E5")
INK = colors.HexColor("#111827")
MUTED = colors.HexColor("#6B7280")
LINE = colors.HexColor("#E5E7EB")
TINT = colors.HexColor("#F5F5FF")
PAGE_W = A4[0] - 40 * mm  # usable width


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


_ONES = ["", "One", "Two", "Three", "Four", "Five", "Six", "Seven", "Eight", "Nine", "Ten", "Eleven", "Twelve", "Thirteen",
         "Fourteen", "Fifteen", "Sixteen", "Seventeen", "Eighteen", "Nineteen"]
_TENS = ["", "", "Twenty", "Thirty", "Forty", "Fifty", "Sixty", "Seventy", "Eighty", "Ninety"]


def _below_hundred(n: int) -> str:
    return _ONES[n] if n < 20 else _TENS[n // 10] + (f" {_ONES[n % 10]}" if n % 10 else "")


def _below_thousand(n: int) -> str:
    out = []
    if n >= 100:
        out.append(f"{_ONES[n // 100]} Hundred")
        n %= 100
    if n:
        out.append(_below_hundred(n))
    return " ".join(out)


def amount_in_words(amount: float) -> str:
    """Indian numbering: 7791000 -> 'Seventy Eight Lakh Nine Thousand ... Rupees Only' (rounded to the rupee)."""
    n = int(round(amount))
    if n == 0:
        return "Zero Rupees Only"
    parts = []
    for unit, size in (("Crore", 10_000_000), ("Lakh", 100_000), ("Thousand", 1_000)):
        q, n = divmod(n, size)
        if q:
            parts.append(f"{_below_hundred(q) if q < 100 else _below_thousand(q)} {unit}")
    if n:
        parts.append(_below_thousand(n))
    return " ".join(parts) + " Rupees Only"


def _footer(company: str, quotation_no: str):
    def draw(canvas, doc):
        canvas.saveState()
        canvas.setStrokeColor(LINE)
        canvas.line(20 * mm, 14 * mm, A4[0] - 20 * mm, 14 * mm)
        canvas.setFont("Helvetica", 8)
        canvas.setFillColor(MUTED)
        canvas.drawString(20 * mm, 9.5 * mm, f"{company}  ·  Quotation {quotation_no}")
        canvas.drawRightString(A4[0] - 20 * mm, 9.5 * mm, f"Page {doc.page}")
        canvas.restoreState()
    return draw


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
    company: str = COMPANY,
    contact_lines: list[str] | None = None,
    rera_number: str | None = None,
    possession_date: str | None = None,
    booking_amount_pct: float | None = None,
    kind: str | None = None,
) -> bytes:
    buf = BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=20 * mm, rightMargin=20 * mm, topMargin=14 * mm, bottomMargin=20 * mm,
                            title=f"Quotation {quotation_no}", author=company)
    base = getSampleStyleSheet()
    st = {
        "brand": ParagraphStyle("brand", parent=base["Normal"], fontName="Helvetica-Bold", fontSize=20, leading=24, textColor=colors.white),
        "brand_sub": ParagraphStyle("brand_sub", parent=base["Normal"], fontSize=9, leading=12, textColor=colors.HexColor("#E0E7FF")),
        "contact": ParagraphStyle("contact", parent=base["Normal"], fontSize=9, leading=12, textColor=colors.white, alignment=TA_RIGHT),
        "title": ParagraphStyle("title", parent=base["Normal"], fontName="Helvetica-Bold", fontSize=22, leading=26, textColor=INK),
        "label": ParagraphStyle("label", parent=base["Normal"], fontSize=7.5, leading=10, textColor=MUTED),
        "value": ParagraphStyle("value", parent=base["Normal"], fontName="Helvetica-Bold", fontSize=10.5, leading=14, textColor=INK),
        "h2": ParagraphStyle("h2", parent=base["Normal"], fontName="Helvetica-Bold", fontSize=11, leading=14, textColor=BRAND, spaceBefore=10, spaceAfter=4),
        "body": ParagraphStyle("body", parent=base["Normal"], fontSize=9.5, leading=13.5, textColor=INK),
        "small": ParagraphStyle("small", parent=base["Normal"], fontSize=8.5, leading=12, textColor=MUTED),
        "words": ParagraphStyle("words", parent=base["Normal"], fontName="Helvetica-Oblique", fontSize=9, leading=12, textColor=MUTED),
    }

    # --- brand band -----------------------------------------------------------------------
    contact = "<br/>".join(contact_lines or [])
    band = Table(
        [[[Paragraph(company, st["brand"]), Paragraph("Premium residences", st["brand_sub"])], Paragraph(contact, st["contact"])]],
        colWidths=[PAGE_W * 0.55, PAGE_W * 0.45],
    )
    band.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), BRAND), ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("LEFTPADDING", (0, 0), (-1, -1), 8 * mm), ("RIGHTPADDING", (0, 0), (-1, -1), 8 * mm),
        ("TOPPADDING", (0, 0), (-1, -1), 5 * mm), ("BOTTOMPADDING", (0, 0), (-1, -1), 5 * mm),
    ]))

    # --- reference boxes ------------------------------------------------------------------
    def box(label, value):
        return [Paragraph(label.upper(), st["label"]), Paragraph(value, st["value"])]

    refs = Table(
        [[box("Quotation no.", f"{quotation_no}"), box("Version", str(version)), box("Issued on", f"{issued_on:%d %b %Y}"),
          box("Valid until", f"{valid_until:%d %b %Y}")]],
        colWidths=[PAGE_W * 0.34, PAGE_W * 0.16, PAGE_W * 0.25, PAGE_W * 0.25],
    )
    refs.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), TINT), ("BOX", (0, 0), (-1, -1), 0.5, LINE), ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LEFTPADDING", (0, 0), (-1, -1), 4 * mm), ("TOPPADDING", (0, 0), (-1, -1), 3.5 * mm), ("BOTTOMPADDING", (0, 0), (-1, -1), 3.5 * mm),
    ]))

    # --- the home ---------------------------------------------------------------------------
    place = ", ".join(x for x in (project_name, project_location) if x) or "—"
    cells = [
        ("Project", place),
        ("Tower", unit.get("tower") or "—"),
        ("Floor", str(unit["floor"]) if unit.get("floor") is not None else "—"),
        ("Unit / room no.", str(unit.get("unit_number", "—"))),
        ("Configuration", str(unit.get("configuration", "—"))),
        ("Carpet area", f"{float(unit['carpet_area']):g} sq ft" if unit.get("carpet_area") else "—"),
    ]
    if unit.get("facing"):
        cells.append(("Facing", unit["facing"]))
    if possession_date:
        cells.append(("Possession", str(possession_date)))
    if rera_number:
        cells.append(("RERA reg. no.", rera_number))
    grid = [[box(*c) for c in cells[i:i + 3]] for i in range(0, len(cells), 3)]
    grid = [row + [""] * (3 - len(row)) for row in grid]
    home = Table(grid, colWidths=[PAGE_W / 3] * 3)
    home.setStyle(TableStyle([
        ("BOX", (0, 0), (-1, -1), 0.5, LINE), ("INNERGRID", (0, 0), (-1, -1), 0.25, LINE), ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LEFTPADDING", (0, 0), (-1, -1), 4 * mm), ("TOPPADDING", (0, 0), (-1, -1), 2 * mm), ("BOTTOMPADDING", (0, 0), (-1, -1), 2 * mm),
    ]))

    # --- price breakdown ----------------------------------------------------------------------
    rows = [["Description", "Amount"], ["Base price", rs(base_price)]]
    if discount_pct:
        rows.append([f"Discount ({discount_pct:g}%)", f"- {rs(discount_amount)}"])
    for key, label in {"gst": "GST", "registration": "Registration & stamp duty", "parking": "Parking", "amenity": "Amenities & club"}.items():
        if charges.get(key):
            rows.append([label, rs(charges[key])])
    rows.append(["Total payable", rs(total)])
    last = len(rows) - 1
    price = Table(rows, colWidths=[PAGE_W * 0.68, PAGE_W * 0.32])
    price.setStyle(TableStyle([
        ("FONTSIZE", (0, 0), (-1, -1), 10), ("ALIGN", (1, 0), (1, -1), "RIGHT"),
        ("BACKGROUND", (0, 0), (-1, 0), INK), ("TEXTCOLOR", (0, 0), (-1, 0), colors.white), ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
        ("ROWBACKGROUNDS", (0, 1), (-1, last - 1), [colors.white, colors.HexColor("#FAFAFA")]),
        ("LINEBELOW", (0, 1), (-1, last - 1), 0.25, LINE),
        ("BACKGROUND", (0, last), (-1, last), BRAND), ("TEXTCOLOR", (0, last), (-1, last), colors.white),
        ("FONTNAME", (0, last), (-1, last), "Helvetica-Bold"), ("FONTSIZE", (0, last), (-1, last), 12),
        ("LEFTPADDING", (0, 0), (-1, -1), 4 * mm), ("RIGHTPADDING", (0, 0), (-1, -1), 4 * mm),
        ("TOPPADDING", (0, 0), (-1, -1), 1.9 * mm), ("BOTTOMPADDING", (0, 0), (-1, -1), 1.9 * mm),
    ]))

    story = [
        band, Spacer(1, 5 * mm),
        Paragraph({"estimate": "Negotiable Quotation", "final": "Final Quotation"}.get(kind or "", "Price Quotation"), st["title"]), Spacer(1, 3 * mm), refs,
        Paragraph("PREPARED FOR", st["h2"]), Paragraph(lead_name, st["value"]),
        Paragraph("THE HOME", st["h2"]), home,
        Paragraph("PRICE BREAKDOWN", st["h2"]), price, Spacer(1, 2 * mm),
        Paragraph(f"Amount in words: {amount_in_words(total)}", st["words"]),
    ]
    if booking_amount_pct:
        booking = total * booking_amount_pct / 100
        story += [Spacer(1, 2 * mm), Paragraph(
            f"<b>Booking amount:</b> {rs(booking)} ({booking_amount_pct:g}% of the total) is payable when you confirm the booking; "
            "the balance follows the payment plan you choose.", st["body"])]
    if note:
        story += [Paragraph("NOTE", st["h2"]), Paragraph(note, st["body"])]
    terms = [
        f"This quotation is valid until {valid_until:%d %b %Y}. Prices and availability are subject to confirmation.",
        "GST, registration and stamp duty are estimates and change with the rates applicable at the time of booking.",
        "This quotation is not a booking and does not reserve the unit.",
    ]
    story.append(KeepTogether([Paragraph("TERMS", st["h2"])] + [Paragraph(f"•&nbsp;&nbsp;{t}", st["small"]) for t in terms]))

    foot = _footer(company, quotation_no)
    doc.build(story, onFirstPage=foot, onLaterPages=foot)
    return buf.getvalue()
