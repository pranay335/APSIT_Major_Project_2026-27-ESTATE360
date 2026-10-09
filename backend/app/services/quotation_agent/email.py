"""The email that carries a quotation: a branded HTML message with the headline figures, a button to review and
respond, and the PDF attached (attached by the caller). Pure — no database."""
from datetime import datetime
from html import escape

from app.core.config import settings
from app.services.quotation.pdf import rs


def build_quotation_email(
    *, lead_name: str, quotation_no: str, version: int, valid_until: datetime, project: dict | None, unit: dict | None,
    base_price: float, discount_pct: float, total: float, respond_url: str,
) -> tuple[str, str, str]:
    """(subject, plain text, html)."""
    first = (lead_name or "there").split()[0]
    company = settings.estate360_company_name
    agent = settings.estate360_agent_name
    phone, mail = settings.estate360_agent_phone.strip(), settings.estate360_agent_email.strip()
    revised = version > 1
    subject = f"Your {'updated ' if revised else ''}quotation {quotation_no} — {(project or {}).get('name') or company}"

    home = ", ".join(x for x in ((project or {}).get("name"), (project or {}).get("location")) if x)
    u = unit or {}
    where = " · ".join(x for x in (
        f"Tower {u['tower']}" if u.get("tower") else None,
        f"Floor {u['floor']}" if u.get("floor") is not None else None,
        f"Unit {u['unit_number']}" if u.get("unit_number") else None,
        u.get("configuration"),
    ) if x)
    valid = f"{valid_until:%d %b %Y}"

    facts: list[tuple[str, str]] = []
    if home:
        facts.append(("Project", home))
    if where:
        facts.append(("Your home", where))
    facts.append(("Base price", rs(base_price)))
    if discount_pct:
        facts.append(("Discount", f"{discount_pct:g}%"))
    facts.append(("Total payable", rs(total)))
    facts.append(("Valid until", valid))

    text_lines = [f"Hi {first},", "", f"Your {'updated ' if revised else ''}quotation from {company} is attached as a PDF.", ""]
    text_lines += [f"{k + ':':<15}{v}" for k, v in facts]
    text_lines += ["", f"Review it, download it again, or tell us what you'd like changed: {respond_url}", "",
                   "Questions? Reach " + agent + (f" on {phone}" if phone else "") + (f" or {mail}" if mail else "") + ".", "",
                   f"Warm regards,\n{agent}\n{company}"]
    text = "\n".join(text_lines)

    def row(label: str, value: str, strong: bool = False) -> str:
        weight = "700" if strong else "600"
        size = "17px" if strong else "14px"
        color = "#4f46e5" if strong else "#111827"
        return (f'<tr><td style="padding:9px 0;width:120px;font-size:13px;color:#6b7280;vertical-align:top;">{escape(label)}</td>'
                f'<td style="padding:9px 0;font-size:{size};color:{color};font-weight:{weight};">{escape(value)}</td></tr>')

    rows = "".join(row(k, v, strong=(k == "Total payable")) for k, v in facts)
    contact = escape(agent)
    if phone:
        contact += f' · <a href="tel:{escape("".join(c for c in phone if c.isdigit() or c == "+"))}" style="color:#4f46e5;text-decoration:none;">{escape(phone)}</a>'
    if mail:
        contact += f' · <a href="mailto:{escape(mail)}" style="color:#4f46e5;text-decoration:none;">{escape(mail)}</a>'
    html = f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>{escape(subject)}</title></head>
<body style="margin:0;padding:0;background:#f3f4f6;font-family:-apple-system,'Segoe UI',Roboto,Helvetica,Arial,sans-serif;">
<div style="display:none;max-height:0;overflow:hidden;">Total {escape(rs(total))} · valid until {escape(valid)} · PDF attached</div>
<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="background:#f3f4f6;padding:24px 12px;"><tr><td align="center">
<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="max-width:560px;background:#ffffff;border-radius:12px;overflow:hidden;">
<tr><td style="background:#4f46e5;padding:22px 28px;color:#ffffff;font-size:18px;font-weight:700;">{escape(company)}</td></tr>
<tr><td style="padding:28px;">
<h1 style="margin:0 0 6px;font-size:22px;color:#111827;">Your {'updated ' if revised else ''}quotation is ready</h1>
<p style="margin:0 0 20px;font-size:15px;line-height:1.55;color:#374151;">Hi {escape(first)}, thank you for visiting{(' ' + escape((project or {}).get('name', ''))) if (project or {}).get('name') else ''}. The full quotation <strong>{escape(quotation_no)}</strong> is attached as a PDF — here are the headlines.</p>
<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="border-top:1px solid #e5e7eb;border-bottom:1px solid #e5e7eb;">{rows}</table>
<p style="margin:24px 0 8px;"><a href="{escape(respond_url)}" style="display:inline-block;background:#4f46e5;color:#ffffff;text-decoration:none;font-weight:600;font-size:15px;padding:12px 22px;border-radius:8px;">Review &amp; respond</a></p>
<p style="margin:0;font-size:13px;color:#6b7280;">Approve it, or ask for changes — one tap, no login.</p>
<p style="margin:22px 0 0;font-size:14px;line-height:1.55;color:#374151;">Questions? Reach {contact}.</p>
<p style="margin:22px 0 0;font-size:14px;color:#374151;">Warm regards,<br><strong>{escape(agent)}</strong><br>{escape(company)}</p>
<!--rera-->
</td></tr></table></td></tr></table></body></html>"""
    return subject, text, html
