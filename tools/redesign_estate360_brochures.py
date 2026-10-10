from __future__ import annotations

from datetime import datetime
from pathlib import Path
import re
import subprocess
import sys

from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_LEFT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.pdfbase.pdfmetrics import stringWidth
from reportlab.platypus import Paragraph
from reportlab.pdfgen import canvas


ROOT = Path(__file__).resolve().parents[1]
INPUT_DIR = ROOT / "Estate360_7_Project_Brochures"
OUTPUT_BASE = ROOT / "output" / "pdf" / "estate360_redesigned_brochures"

PAGE_W, PAGE_H = A4
MARGIN = 18 * mm


PROJECTS = [
    {
        "source": "01_GRANDEUR_THANE.pdf",
        "title": "Estate360 Grandeur Thane",
        "short": "Grandeur Thane",
        "location": "Thane West, Thane",
        "rera": "DEMO-RERA-001",
        "possession": "31 December 2026",
        "summary": "A considered collection of 1, 2 and 3 BHK residences, with four available homes to compare by area, orientation and listed amenities.",
        "price": "Rs. 52L - Rs. 1.25Cr",
        "available": "4 homes",
        "mood": ["#173F3F", "#C49A5A", "#F7F1E8", "#E6B17E"],
        "units": [
            ("A-102", "1 BHK", "Rs. 52 Lakh", "480 sq. ft.", "Tower A - 1st Floor", "North", "Gym, Security, Power Backup"),
            ("A-101", "2 BHK", "Rs. 80 Lakh", "720 sq. ft.", "Tower A - 1st Floor", "East", "Clubhouse, Gym, Swimming Pool, Covered Parking"),
            ("A-201", "2 BHK", "Rs. 82 Lakh", "750 sq. ft.", "Tower A - 2nd Floor", "East", "Clubhouse, Gym, Swimming Pool, Children's Play Area"),
            ("B-301", "3 BHK", "Rs. 1.25 Crore", "1,050 sq. ft.", "Tower B - 3rd Floor", "West", "Clubhouse, Gym, Swimming Pool, Tennis Court"),
        ],
    },
    {
        "source": "02_PARK_RESIDENCES.pdf",
        "title": "Estate360 Park Residences",
        "short": "Park Residences",
        "location": "Ghodbunder Road, Thane",
        "rera": "DEMO-RERA-002",
        "possession": "30 June 2027",
        "summary": "A garden-led residential selection on Ghodbunder Road, offering 1, 2 and 3 BHK options across three available units.",
        "price": "Rs. 48L - Rs. 1.15Cr",
        "available": "3 homes",
        "mood": ["#214C35", "#8EAD71", "#F4F0E6", "#D8A448"],
        "units": [
            ("P-101", "1 BHK", "Rs. 48 Lakh", "450 sq. ft.", "Wing 1 - 1st Floor", "North", "Garden, Gym, Jogging Track"),
            ("P-202", "2 BHK", "Rs. 74 Lakh", "680 sq. ft.", "Wing 1 - 2nd Floor", "East", "Garden, Gym, Clubhouse, Power Backup"),
            ("P-303", "3 BHK", "Rs. 1.15 Crore", "1,100 sq. ft.", "Wing 2 - 3rd Floor", "Garden facing", "Garden, Gym, Swimming Pool, Covered Parking"),
        ],
    },
    {
        "source": "03_PALM_MEADOWS.pdf",
        "title": "Estate360 Palm Meadows",
        "short": "Palm Meadows",
        "location": "Vashi, Navi Mumbai",
        "rera": "DEMO-RERA-003",
        "possession": "31 March 2027",
        "summary": "A four-home selection in Vashi, with configurations from 1 BHK to 3 BHK and a choice of recreation-focused amenities.",
        "price": "Rs. 58L - Rs. 1.28Cr",
        "available": "4 homes",
        "mood": ["#164A52", "#79A889", "#F6EFE4", "#CBA56B"],
        "units": [
            ("V-301", "1 BHK", "Rs. 58 Lakh", "500 sq. ft.", "Tower 2 - 3rd Floor", "North", "Gym, Security, Intercom"),
            ("V-101", "2 BHK", "Rs. 95 Lakh", "800 sq. ft.", "Tower 1 - 1st Floor", "East", "Gym, Clubhouse, Security, Covered Parking"),
            ("V-201", "3 BHK", "Rs. 1.20 Crore", "1,200 sq. ft.", "Tower 1 - 2nd Floor", "North-East", "Gym, Clubhouse, Swimming Pool, Squash Court"),
            ("V-202", "3 BHK", "Rs. 1.28 Crore", "1,250 sq. ft.", "Tower 1 - 2nd Floor", "East", "Gym, Clubhouse, Swimming Pool, Private Terrace"),
        ],
    },
    {
        "source": "04_SEA_BREEZE.pdf",
        "title": "Estate360 Sea Breeze",
        "short": "Sea Breeze",
        "location": "Kharghar, Navi Mumbai",
        "rera": "DEMO-RERA-004",
        "possession": "31 October 2026",
        "summary": "A focused collection of 2 and 3 BHK residences in Kharghar, including homes with hill-facing and sea-facing orientations.",
        "price": "Rs. 85L - Rs. 1.22Cr",
        "available": "3 homes",
        "mood": ["#143D59", "#5CA6A6", "#F3EEE5", "#D5A253"],
        "units": [
            ("S-101", "2 BHK", "Rs. 85 Lakh", "760 sq. ft.", "1st Floor", "West", "Clubhouse, Gym, Children's Play Area"),
            ("S-201", "3 BHK", "Rs. 1.18 Crore", "1,180 sq. ft.", "2nd Floor", "Hills facing", "Clubhouse, Gym, Swimming Pool, Landscape Garden"),
            ("S-301", "3 BHK", "Rs. 1.22 Crore", "1,220 sq. ft.", "3rd Floor", "Sea facing", "Clubhouse, Gym, Swimming Pool, Jogging Track"),
        ],
    },
    {
        "source": "05_SKYLINE_TOWERS.pdf",
        "title": "Estate360 Skyline Towers",
        "short": "Skyline Towers",
        "location": "Powai, Mumbai",
        "rera": "DEMO-RERA-005",
        "possession": "31 March 2028",
        "summary": "A premium three-residence collection in Powai, including a 3 BHK penthouse and lake-facing outlooks as listed.",
        "price": "Rs. 85L - Rs. 2.40Cr",
        "available": "3 homes",
        "mood": ["#202D3A", "#A98352", "#F2ECE4", "#6B8FA6"],
        "units": [
            ("SK-101", "1 BHK", "Rs. 85 Lakh", "520 sq. ft.", "1st Floor", "Lake facing", "Gym, Infinity Pool, High-speed Elevators"),
            ("SK-201", "2 BHK", "Rs. 1.55 Crore", "850 sq. ft.", "2nd Floor", "Lake facing", "Gym, Infinity Pool, Clubhouse, Valet Parking"),
            ("SK-301", "3 BHK Penthouse", "Rs. 2.40 Crore", "1,400 sq. ft.", "3rd Floor", "Lake view", "Gym, Infinity Pool, Spa, Concierge, Sky Lounge"),
        ],
    },
    {
        "source": "06_PRIME_VISTA.pdf",
        "title": "Estate360 Prime Vista",
        "short": "Prime Vista",
        "location": "Andheri East, Mumbai",
        "rera": "DEMO-RERA-006",
        "possession": "30 September 2027",
        "summary": "A compact-to-spacious mix in Andheri East, from a studio residence to 2 BHK homes, with three available units.",
        "price": "Rs. 45L - Rs. 1.35Cr",
        "available": "3 homes",
        "mood": ["#263447", "#B77E58", "#F6EFE7", "#7D9D9C"],
        "units": [
            ("PV-301", "Studio", "Rs. 45 Lakh", "350 sq. ft.", "Tower B - 3rd Floor", "North", "Gym, Security, WiFi Zone"),
            ("PV-101", "1 BHK", "Rs. 75 Lakh", "460 sq. ft.", "Tower A - 1st Floor", "Road facing", "Gym, Security, Elevator"),
            ("PV-201", "2 BHK", "Rs. 1.35 Crore", "780 sq. ft.", "Tower A - 2nd Floor", "East", "Gym, Clubhouse, Covered Parking"),
        ],
    },
    {
        "source": "07_SKYLINE_RESIDENCY.pdf",
        "title": "Skyline Residency",
        "short": "Skyline Residency",
        "location": "Thane",
        "rera": "P51700012345",
        "possession": "Not specified",
        "summary": "Two available 2 BHK residences in Thane. Facing and amenity information was not recorded in the supplied inventory.",
        "price": "Rs. 85L - Rs. 88L",
        "available": "2 homes",
        "mood": ["#2F4057", "#A88E64", "#F4EFE6", "#8BA6A9"],
        "units": [
            ("A-101", "2 BHK", "Rs. 85 Lakh", "650 sq. ft.", "Tower A - 1st Floor", "Not recorded", "Not recorded in supplied data"),
            ("A-102", "2 BHK", "Rs. 88 Lakh", "680 sq. ft.", "Tower A - 1st Floor", "Not recorded", "Not recorded in supplied data"),
        ],
    },
]


styles = getSampleStyleSheet()
BODY = ParagraphStyle(
    "EstateBody",
    parent=styles["BodyText"],
    fontName="Helvetica",
    fontSize=9.4,
    leading=13,
    textColor=colors.HexColor("#263238"),
    spaceAfter=0,
)
BODY_SMALL = ParagraphStyle(
    "EstateBodySmall",
    parent=BODY,
    fontSize=8,
    leading=10.5,
)
CAPTION = ParagraphStyle(
    "EstateCaption",
    parent=BODY,
    fontName="Helvetica-Bold",
    fontSize=7.4,
    leading=9,
    textColor=colors.HexColor("#6A6A6A"),
)
WHITE_BODY = ParagraphStyle(
    "EstateWhiteBody",
    parent=BODY,
    fontSize=10,
    leading=14,
    textColor=colors.white,
)


def hex_color(value: str) -> colors.Color:
    return colors.HexColor(value)


def clean_filename(name: str) -> str:
    return re.sub(r"[^A-Za-z0-9]+", "_", name).strip("_")


def ensure_unique_dir(base: Path) -> Path:
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    candidate = base / timestamp
    counter = 2
    while candidate.exists():
        candidate = base / f"{timestamp}_{counter}"
        counter += 1
    candidate.mkdir(parents=True, exist_ok=False)
    return candidate


def paragraph(c: canvas.Canvas, text: str, x: float, y_top: float, w: float, style: ParagraphStyle) -> float:
    item = Paragraph(text.replace("&", "&amp;"), style)
    _, h = item.wrap(w, PAGE_H)
    item.drawOn(c, x, y_top - h)
    return h


def pill(c: canvas.Canvas, x: float, y: float, w: float, h: float, label: str, bg, fg=colors.white, font_size=8.5):
    c.setFillColor(bg)
    c.roundRect(x, y, w, h, radius=h / 2, fill=1, stroke=0)
    c.setFillColor(fg)
    c.setFont("Helvetica-Bold", font_size)
    c.drawCentredString(x + w / 2, y + h / 2 - font_size * 0.35, label.upper())


def draw_footer(c: canvas.Canvas, project: dict, page_no: int, primary):
    c.setStrokeColor(colors.HexColor("#D8D1C5"))
    c.setLineWidth(0.6)
    c.line(MARGIN, 13 * mm, PAGE_W - MARGIN, 13 * mm)
    c.setFillColor(colors.HexColor("#6C6C6C"))
    c.setFont("Helvetica-Bold", 7)
    c.drawString(MARGIN, 8 * mm, "ESTATE360 PROPERTY COLLECTION")
    c.setFont("Helvetica", 7)
    c.drawCentredString(PAGE_W / 2, 8 * mm, project["short"].upper())
    c.setFillColor(primary)
    c.setFont("Helvetica-Bold", 7.5)
    c.drawRightString(PAGE_W - MARGIN, 8 * mm, f"{page_no}/3")


def draw_decor(c: canvas.Canvas, primary, accent, cream):
    c.setFillColor(cream)
    c.rect(0, 0, PAGE_W, PAGE_H, fill=1, stroke=0)
    c.setFillColor(primary)
    c.rect(0, PAGE_H - 74 * mm, PAGE_W, 74 * mm, fill=1, stroke=0)
    c.setFillColor(accent)
    c.circle(PAGE_W - 30 * mm, PAGE_H - 27 * mm, 43 * mm, fill=1, stroke=0)
    c.setFillColor(colors.Color(1, 1, 1, alpha=0.10))
    for i in range(7):
        x = 22 * mm + i * 11 * mm
        c.roundRect(x, PAGE_H - 61 * mm + (i % 2) * 3 * mm, 5 * mm, 35 * mm, 2 * mm, fill=1, stroke=0)


def metric_block(c, x, y, w, title, value, primary, accent):
    c.setFillColor(colors.white)
    c.roundRect(x, y, w, 23 * mm, 4 * mm, fill=1, stroke=0)
    c.setFillColor(accent)
    c.roundRect(x, y + 20.5 * mm, w, 2.5 * mm, 1.2 * mm, fill=1, stroke=0)
    c.setFillColor(colors.HexColor("#7A756D"))
    c.setFont("Helvetica-Bold", 7)
    c.drawString(x + 4 * mm, y + 13.5 * mm, title.upper())
    c.setFillColor(primary)
    c.setFont("Helvetica-Bold", 14)
    c.drawString(x + 4 * mm, y + 5 * mm, value)


def cover_page(c: canvas.Canvas, project: dict):
    primary, accent, cream, soft = [hex_color(x) for x in project["mood"]]
    draw_decor(c, primary, accent, cream)
    c.setFillColor(colors.white)
    c.setFont("Helvetica-Bold", 11)
    c.drawString(MARGIN, PAGE_H - 22 * mm, "ESTATE360")
    pill(c, PAGE_W - MARGIN - 42 * mm, PAGE_H - 26 * mm, 42 * mm, 9 * mm, f"RERA {project['rera']}", colors.Color(1, 1, 1, alpha=0.18), colors.white, 6.8)

    c.setFont("Helvetica-Bold", 9)
    c.setFillColor(accent)
    c.drawString(MARGIN, PAGE_H - 47 * mm, "RESIDENCE COLLECTION")
    c.setFillColor(colors.white)
    c.setFont("Helvetica-Bold", 30)
    title_lines = project["title"].split(" ", 1)
    c.drawString(MARGIN, PAGE_H - 61 * mm, title_lines[0])
    if len(title_lines) > 1:
        c.drawString(MARGIN, PAGE_H - 74 * mm, title_lines[1])
    c.setFillColor(primary)
    c.setFont("Helvetica-Bold", 10)
    c.drawString(MARGIN, PAGE_H - 87 * mm, project["location"].upper())

    text_x = MARGIN
    text_top = PAGE_H - 104 * mm
    paragraph(c, project["summary"], text_x, text_top, PAGE_W - 2 * MARGIN, BODY)

    y = PAGE_H - 145 * mm
    gap = 5 * mm
    block_w = (PAGE_W - 2 * MARGIN - 2 * gap) / 3
    metric_block(c, MARGIN, y, block_w, "Base Price", project["price"], primary, accent)
    metric_block(c, MARGIN + block_w + gap, y, block_w, "Available", project["available"], primary, accent)
    metric_block(c, MARGIN + 2 * (block_w + gap), y, block_w, "Possession", project["possession"], primary, accent)

    c.setFillColor(soft)
    c.roundRect(MARGIN, 70 * mm, PAGE_W - 2 * MARGIN, 42 * mm, 5 * mm, fill=1, stroke=0)
    c.setFillColor(primary)
    c.setFont("Helvetica-Bold", 11)
    c.drawString(MARGIN + 8 * mm, 97 * mm, "At a glance")
    paragraph(
        c,
        f"{len(project['units'])} listed residences with configuration, carpet area, building position, facing and amenity details organized for easier comparison.",
        MARGIN + 8 * mm,
        91 * mm,
        PAGE_W - 2 * MARGIN - 16 * mm,
        BODY,
    )
    c.setStrokeColor(primary)
    c.setLineWidth(1)
    c.line(MARGIN + 8 * mm, 80 * mm, PAGE_W - MARGIN - 8 * mm, 80 * mm)
    c.setFillColor(colors.HexColor("#4E4B45"))
    c.setFont("Helvetica", 8.5)
    c.drawString(MARGIN + 8 * mm, 74 * mm, "Prices are base prices before statutory charges. Confirm current availability and final costs before booking.")
    draw_footer(c, project, 1, primary)


def unit_card(c, x, y_top, w, h, unit, primary, accent, cream):
    code, config, price, area, building, facing, amenities = unit
    y = y_top - h
    c.setFillColor(colors.white)
    c.roundRect(x, y, w, h, 4 * mm, fill=1, stroke=0)
    c.setStrokeColor(colors.HexColor("#DED6CA"))
    c.roundRect(x, y, w, h, 4 * mm, fill=0, stroke=1)
    c.setFillColor(primary)
    c.roundRect(x, y + h - 17 * mm, w, 17 * mm, 4 * mm, fill=1, stroke=0)
    c.setFillColor(accent)
    c.roundRect(x + 5 * mm, y + h - 12.5 * mm, 20 * mm, 7 * mm, 3.5 * mm, fill=1, stroke=0)
    c.setFillColor(colors.white)
    c.setFont("Helvetica-Bold", 7.5)
    c.drawCentredString(x + 15 * mm, y + h - 10.4 * mm, "AVAILABLE")
    c.setFont("Helvetica-Bold", 13)
    c.drawString(x + 29 * mm, y + h - 11.8 * mm, config)
    c.setFont("Helvetica", 8)
    c.drawRightString(x + w - 5 * mm, y + h - 10.8 * mm, code)

    c.setFillColor(primary)
    c.setFont("Helvetica-Bold", 15)
    c.drawString(x + 6 * mm, y + h - 27 * mm, price)
    c.setFillColor(colors.HexColor("#77716A"))
    c.setFont("Helvetica-Bold", 6.8)
    c.drawString(x + 6 * mm, y + h - 32 * mm, "BASE PRICE")

    labels = [("Carpet area", area), ("Location", building), ("Facing", facing)]
    yy = y + h - 39 * mm
    for label, value in labels:
        c.setFillColor(colors.HexColor("#8A847A"))
        c.setFont("Helvetica-Bold", 6.8)
        c.drawString(x + 6 * mm, yy, label.upper())
        c.setFillColor(colors.HexColor("#222222"))
        c.setFont("Helvetica", 8.6)
        c.drawString(x + 38 * mm, yy, value)
        yy -= 8.5 * mm

    c.setFillColor(cream)
    c.roundRect(x + 5 * mm, y + 6 * mm, w - 10 * mm, 15 * mm, 2.5 * mm, fill=1, stroke=0)
    c.setFillColor(primary)
    c.setFont("Helvetica-Bold", 6.8)
    c.drawString(x + 8 * mm, y + 16.7 * mm, "AMENITIES")
    paragraph(c, amenities, x + 8 * mm, y + 13.6 * mm, w - 16 * mm, BODY_SMALL)


def residences_page(c: canvas.Canvas, project: dict):
    primary, accent, cream, soft = [hex_color(x) for x in project["mood"]]
    c.setFillColor(cream)
    c.rect(0, 0, PAGE_W, PAGE_H, fill=1, stroke=0)
    c.setFillColor(primary)
    c.rect(0, PAGE_H - 31 * mm, PAGE_W, 31 * mm, fill=1, stroke=0)
    c.setFillColor(colors.white)
    c.setFont("Helvetica-Bold", 9)
    c.drawString(MARGIN, PAGE_H - 16 * mm, "AVAILABLE RESIDENCES")
    c.setFont("Helvetica-Bold", 16)
    c.drawString(MARGIN, PAGE_H - 25 * mm, f"{project['short']} inventory")
    pill(c, PAGE_W - MARGIN - 30 * mm, PAGE_H - 23 * mm, 30 * mm, 8 * mm, project["available"], accent, colors.white, 7.2)

    cols = 2
    gap = 7 * mm
    card_w = (PAGE_W - 2 * MARGIN - gap) / cols
    card_h = 78 * mm if len(project["units"]) <= 4 else 68 * mm
    start_y = PAGE_H - 43 * mm
    for i, unit in enumerate(project["units"]):
        row, col = divmod(i, 2)
        x = MARGIN + col * (card_w + gap)
        y_top = start_y - row * (card_h + 7 * mm)
        unit_card(c, x, y_top, card_w, card_h, unit, primary, accent, colors.white)

    c.setFillColor(colors.HexColor("#4E4B45"))
    paragraph(c, "Use these cards as a comparison guide. Unit-level amenities reflect the supplied inventory records and may not apply to every residence in the project.", MARGIN, 34 * mm, PAGE_W - 2 * MARGIN, BODY_SMALL)
    draw_footer(c, project, 2, primary)


def guide_page(c: canvas.Canvas, project: dict):
    primary, accent, cream, soft = [hex_color(x) for x in project["mood"]]
    c.setFillColor(cream)
    c.rect(0, 0, PAGE_W, PAGE_H, fill=1, stroke=0)
    c.setFillColor(primary)
    c.rect(0, PAGE_H - 43 * mm, PAGE_W, 43 * mm, fill=1, stroke=0)
    c.setFillColor(colors.white)
    c.setFont("Helvetica-Bold", 9)
    c.drawString(MARGIN, PAGE_H - 18 * mm, "ESTATE360 / BUYER GUIDE")
    c.setFont("Helvetica-Bold", 23)
    c.drawString(MARGIN, PAGE_H - 31 * mm, "Make an informed choice")
    paragraph(c, "A clear snapshot of the project, the amenities recorded for available homes, and the next steps before booking.", MARGIN, PAGE_H - 47 * mm, PAGE_W - 2 * MARGIN, BODY)

    top = PAGE_H - 87 * mm
    box_w = (PAGE_W - 2 * MARGIN - 2 * 5 * mm) / 3
    metric_block(c, MARGIN, top, box_w, "Location", project["location"], primary, accent)
    metric_block(c, MARGIN + box_w + 5 * mm, top, box_w, "RERA", project["rera"], primary, accent)
    metric_block(c, MARGIN + 2 * (box_w + 5 * mm), top, box_w, "Possession", project["possession"], primary, accent)

    left_x = MARGIN
    right_x = PAGE_W / 2 + 4 * mm
    y_top = PAGE_H - 123 * mm
    c.setFillColor(primary)
    c.setFont("Helvetica-Bold", 13)
    c.drawString(left_x, y_top, "Amenities by unit")
    y = y_top - 10 * mm
    for code, config, _price, _area, _building, _facing, amenities in project["units"]:
        c.setFillColor(colors.white)
        c.roundRect(left_x, y - 16 * mm, PAGE_W / 2 - MARGIN - 6 * mm, 14 * mm, 2.5 * mm, fill=1, stroke=0)
        c.setFillColor(primary)
        c.setFont("Helvetica-Bold", 8.5)
        c.drawString(left_x + 4 * mm, y - 7 * mm, f"{code}  {config}")
        c.setFillColor(colors.HexColor("#4A4A4A"))
        paragraph(c, amenities if "Not recorded" not in amenities else "No amenities recorded in supplied data", left_x + 4 * mm, y - 10 * mm, PAGE_W / 2 - MARGIN - 14 * mm, BODY_SMALL)
        y -= 18 * mm

    c.setFillColor(primary)
    c.setFont("Helvetica-Bold", 13)
    c.drawString(right_x, y_top, "Next step")
    c.setFillColor(soft)
    c.roundRect(right_x, y_top - 39 * mm, PAGE_W - MARGIN - right_x, 32 * mm, 4 * mm, fill=1, stroke=0)
    c.setFillColor(primary)
    c.setFont("Helvetica-Bold", 12)
    c.drawString(right_x + 6 * mm, y_top - 18 * mm, "Request a site visit or cost sheet")
    paragraph(c, "Contact Estate360 to confirm inventory, charges and booking procedure before making a booking decision.", right_x + 6 * mm, y_top - 23 * mm, PAGE_W - MARGIN - right_x - 12 * mm, BODY)

    c.setFillColor(primary)
    c.setFont("Helvetica-Bold", 13)
    c.drawString(right_x, y_top - 56 * mm, "Important information")
    legal = (
        f"RERA: {project['rera']}. Possession: {project['possession']}. Prices are base prices before GST, stamp duty and registration. "
        "Verify registration particulars, possession status, current availability, final charges and legal documents before booking. "
        "Images and brochure copy are illustrative; this document does not replace statutory disclosures or the agreement for sale."
    )
    c.setFillColor(colors.white)
    c.roundRect(right_x, y_top - 107 * mm, PAGE_W - MARGIN - right_x, 44 * mm, 4 * mm, fill=1, stroke=0)
    paragraph(c, legal, right_x + 6 * mm, y_top - 69 * mm, PAGE_W - MARGIN - right_x - 12 * mm, BODY_SMALL)

    draw_footer(c, project, 3, primary)


def build_pdf(project: dict, out_dir: Path) -> Path:
    out_path = out_dir / f"{clean_filename(project['short'])}_Redesigned_Brochure.pdf"
    c = canvas.Canvas(str(out_path), pagesize=A4)
    c.setTitle(f"{project['title']} - Redesigned Brochure")
    cover_page(c, project)
    c.showPage()
    residences_page(c, project)
    c.showPage()
    guide_page(c, project)
    c.save()
    return out_path


def main() -> int:
    missing = [p["source"] for p in PROJECTS if not (INPUT_DIR / p["source"]).exists()]
    if missing:
        print(f"Missing source PDFs: {missing}", file=sys.stderr)
        return 1

    out_dir = ensure_unique_dir(OUTPUT_BASE)
    outputs = [build_pdf(project, out_dir) for project in PROJECTS]
    print(out_dir)
    for output in outputs:
        print(output)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
