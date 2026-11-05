"""The email that carries a quotation: a branded HTML message with the headline figures, a button to review and
respond, and the PDF attached (attached by the caller). Pure — no database."""
from datetime import datetime
from html import escape

from app.core.config import settings
from app.services.channels.email_theme import button, render_email
from app.services.quotation.pdf import rs


def build_quotation_email(
    *, lead_name: str, quotation_no: str, version: int, valid_until: datetime, project: dict | None, unit: dict | None,
    base_price: float, discount_pct: float, total: float, respond_url: str, kind: str | None = None,
) -> tuple[str, str, str]:
    """(subject, plain text, html). `kind` is "estimate" (before the visit) or "final" (after it); older quotations have none."""
    first = (lead_name or "there").split()[0]
    company = settings.estate360_company_name
    agent = settings.estate360_agent_name
    phone, mail = settings.estate360_agent_phone.strip(), settings.estate360_agent_email.strip()
    revised = version > 1
    word = "negotiable " if kind == "estimate" else "final " if kind == "final" else ("updated " if revised else "")
    subject = f"Your {word}quotation {quotation_no} — {(project or {}).get('name') or company}"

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

    text_lines = [f"Hi {first},", "", f"Your {word}quotation from {company} is attached as a PDF.", ""]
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
    chosen = (project or {}).get("name", "")
    if kind == "final":
        lead_in = f"Hi {escape(first)}, thank you for visiting{(' ' + escape(chosen)) if chosen else ''}. Here is your final quotation. "
    elif kind == "estimate" or not revised:
        lead_in = f"Hi {escape(first)}, thank you for choosing{(' ' + escape(chosen)) if chosen else ' your home'}. "
    else:
        lead_in = f"Hi {escape(first)}, "
    after = (
        "This is your final quotation after the visit. Approve it and we will send you the booking details."
        if kind == "final" else "After this, we will confirm your site visit."
        if kind == "estimate" else "After this, we will help you pick a time for a site visit."
    )
    body_html = (
        f'<p style="margin:0 0 20px;font-size:15px;line-height:1.55;color:#374151;">{lead_in}The full quotation <strong>{escape(quotation_no)}</strong> is attached as a PDF - here are the headlines.</p>'
        f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="border-top:1px solid #e5e7eb;border-bottom:1px solid #e5e7eb;">{rows}</table>'
        + button("Review & respond", respond_url)
        + f'<p style="margin:0;font-size:13px;color:#6b7280;">Approve it, or ask for changes - one tap, no login. {escape(after)}</p>'
    )
    html = render_email(
        step=5 if kind == "final" else 3, subject=subject,
        kicker="Step 5 of 5 - Your final quotation" if kind == "final" else "Step 3 of 5 - Your negotiable quotation" if kind == "estimate" else "Step 3 of 5 - Your quotation",
        heading=f"Your {word}quotation is ready", body_html=body_html,
        preheader=f"Total {rs(total)} - valid until {valid} - PDF attached",
    )
    return subject, text, html
