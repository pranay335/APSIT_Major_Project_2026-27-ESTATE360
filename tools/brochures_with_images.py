"""Create image-led brochure editions without overwriting previous PDFs."""
from pathlib import Path
from html import escape

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.lib.utils import ImageReader
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas
from reportlab.platypus import Paragraph

from redesign_estate360_brochures import PROJECTS, ROOT, ensure_unique_dir, clean_filename

W, H = A4
M = 18 * mm
CW = W - 2 * M
ASSETS = ROOT / "output" / "imagegen" / "brochure-concepts"
OUT = ROOT / "output" / "pdf" / "estate360_illustrated_brochures"
INK = colors.HexColor("#182B30")
MUTED = colors.HexColor("#58666B")
RULE = colors.HexColor("#DDE4E5")
FONT = "Helvetica"
BOLD = "Helvetica-Bold"
DISPLAY = "Times-Roman"
for name, filename in (("BrochureSans", "calibri.ttf"), ("BrochureBold", "calibrib.ttf"), ("BrochureDisplay", "georgia.ttf")):
    path = Path("C:/Windows/Fonts") / filename
    if path.exists():
        pdfmetrics.registerFont(TTFont(name, str(path)))
if "BrochureSans" in pdfmetrics.getRegisteredFontNames():
    FONT, BOLD, DISPLAY = "BrochureSans", "BrochureBold", "BrochureDisplay"


def text(c, value, x, top, width=CW, size=10, font=None, color=INK, leading=None):
    p = Paragraph(escape(str(value)), ParagraphStyle("copy", fontName=font or FONT, fontSize=size,
                  leading=leading or size * 1.35, textColor=color))
    _, height = p.wrap(width, H)
    p.drawOn(c, x, top - height)
    return height


def photo(c, filename, x, y, width, height):
    image = ImageReader(str(ASSETS / filename))
    iw, ih = image.getSize()
    scale = max(width / iw, height / ih)
    c.saveState()
    clip = c.beginPath()
    clip.rect(x, y, width, height)
    c.clipPath(clip, stroke=0)
    c.drawImage(image, x + (width - iw * scale) / 2, y + (height - ih * scale) / 2,
                width=iw * scale, height=ih * scale)
    c.restoreState()


def base(c, p, page):
    primary = colors.HexColor(p["mood"][0])
    c.setFillColor(colors.white)
    c.rect(0, 0, W, H, fill=1, stroke=0)
    text(c, "ESTATE360", M, H - 13 * mm, size=11, font=BOLD, color=primary)
    text(c, "THE RESIDENCE COLLECTION", W - M - 63 * mm, H - 14 * mm, 63 * mm, 8, color=MUTED)
    c.setStrokeColor(RULE)
    c.line(M, 15 * mm, W - M, 15 * mm)
    text(c, p["short"].upper(), M, 12 * mm, 120 * mm, 7, color=MUTED)
    text(c, f"{page} / 3", W - M - 12 * mm, 12 * mm, 12 * mm, 7, color=primary)
    return primary


def cover(c, p):
    primary = base(c, p, 1)
    text(c, p["short"], M, H - 35 * mm, size=32, font=DISPLAY, color=primary)
    text(c, p["location"], M, H - 54 * mm, size=11, color=MUTED)
    photo(c, "architecture.png", 0, 110 * mm, W, 116 * mm)
    text(c, "AI-generated architectural illustration. Not an actual project photograph.", M, 106 * mm, size=7, color=MUTED)
    gap = 6 * mm
    col = (CW - gap * 2) / 3
    for i, (label, value) in enumerate((("BASE PRICE RANGE", p["price"]), ("LISTED HOMES", p["available"]), ("POSSESSION", p["possession"]))):
        x = M + i * (col + gap)
        text(c, label, x, 93 * mm, col, 7.5, BOLD, MUTED)
        text(c, value, x, 85 * mm, col, 12, BOLD, primary)
    c.setStrokeColor(RULE)
    c.line(M, 67 * mm, W - M, 67 * mm)
    text(c, "Find the space that feels right.", M, 59 * mm, size=19, font=DISPLAY, color=primary)
    text(c, p["summary"], M, 47 * mm, size=10)
    text(c, f"RERA REGISTRATION  {p['rera']}", M, 26 * mm, size=8, font=BOLD, color=primary)


def residences(c, p):
    primary = base(c, p, 2)
    text(c, "The residences", M, H - 34 * mm, size=28, font=DISPLAY, color=primary)
    text(c, "Compare the homes, then choose your shortlist.", M, H - 50 * mm, size=11, color=MUTED)
    top = H - 68 * mm
    for unit in p["units"]:
        code, config, price, area, building, facing, amenities = unit
        c.setFillColor(colors.HexColor("#F3F6F5"))
        c.rect(M, top - 39 * mm, CW, 39 * mm, fill=1, stroke=0)
        c.setFillColor(primary)
        c.rect(M, top - 39 * mm, 1.2 * mm, 39 * mm, fill=1, stroke=0)
        text(c, f"{code}  /  {config}", M + 5 * mm, top - 4 * mm, 99 * mm, 13, BOLD, primary)
        text(c, price, W - M - 59 * mm, top - 4 * mm, 54 * mm, 13, BOLD, primary)
        text(c, f"{area}  |  {building}  |  {facing}", M + 5 * mm, top - 13 * mm, CW - 10 * mm, 9)
        text(c, "AMENITIES", M + 5 * mm, top - 23 * mm, 25 * mm, 7.5, BOLD, MUTED)
        text(c, amenities, M + 34 * mm, top - 22 * mm, CW - 39 * mm, 9)
        top -= 44 * mm
    text(c, "Inventory at a glance", M, top - 2 * mm, size=14, font=DISPLAY, color=primary)
    text(c, "The listed prices are base prices. Availability, prices and unit-specific amenities must be confirmed with the sales team before booking.", M, top - 12 * mm, size=9, color=MUTED)


def guide(c, p):
    primary = base(c, p, 3)
    text(c, "Picture your everyday", M, H - 34 * mm, size=27, font=DISPLAY, color=primary)
    photo(c, "interior.png", M, 159 * mm, CW, 84 * mm)
    text(c, "AI-generated interior illustration. Layout, finishes and furnishings are not project specifications.", M, 155 * mm, size=7, color=MUTED)
    text(c, "Your next chapter, in three steps", M, 141 * mm, size=20, font=DISPLAY, color=primary)
    steps = [("01", "Choose your home", "Compare the listed configurations, carpet areas, orientation and amenities."),
             ("02", "Experience the location", "Ask the Estate360 team to arrange a site visit and confirm the unit you would like to view."),
             ("03", "Review the complete cost", "Request a current cost sheet, payment schedule and registration documents before booking.")]
    top = 126 * mm
    for number, title, body in steps:
        text(c, number, M, top, 15 * mm, 17, DISPLAY, primary)
        text(c, title, M + 20 * mm, top, CW - 20 * mm, 11, BOLD, primary)
        text(c, body, M + 20 * mm, top - 7 * mm, CW - 20 * mm, 9, color=MUTED)
        top -= 24 * mm
    c.setStrokeColor(RULE)
    c.line(M, 52 * mm, W - M, 52 * mm)
    text(c, "PROJECT PARTICULARS", M, 47 * mm, size=7.5, font=BOLD, color=primary)
    text(c, f"{p['location']}  |  RERA: {p['rera']}  |  Possession: {p['possession']}", M, 41 * mm, size=8)
    text(c, "Images are AI-generated concepts, not photographs or representations of this development. Prices exclude statutory charges. Verify current availability, registration, possession and final costs. This brochure does not replace the agreement for sale.", M, 32 * mm, size=7.5, color=MUTED)


def main():
    for filename in ("architecture.png", "interior.png"):
        if not (ASSETS / filename).is_file():
            raise FileNotFoundError(ASSETS / filename)
    folder = ensure_unique_dir(OUT)
    for p in PROJECTS:
        path = folder / f"{clean_filename(p['short'])}_Illustrated_Brochure.pdf"
        c = canvas.Canvas(str(path), pagesize=A4, pageCompression=1)
        c.setTitle(f"{p['title']} - Illustrated brochure")
        for draw in (cover, residences, guide):
            draw(c, p)
            c.showPage()
        c.save()
    print(folder)


if __name__ == "__main__":
    main()
