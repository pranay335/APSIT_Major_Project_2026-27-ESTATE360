"""One look for every email in the buying journey.

The journey a lead is walked through is Properties -> Your choice -> Negotiable -> Site visit -> Final quotation. Every
email in it is wrapped by `render_email`, which draws the same header and a progress tracker showing
where the lead is, so the four messages read as one conversation. The `<!--rera-->` marker is kept
before the footer: the channel layer swaps it for the RERA disclosure (FR-GOV-004).
"""
from html import escape

from app.core.config import settings

STEPS = ("Properties", "Your choice", "Negotiable", "Site visit", "Final quotation")
BRAND = "#4f46e5"


def tracker(step: int) -> str:
    """One dot per step; steps before `step` are done, `step` is current. Table-based so email clients keep it."""
    cells = []
    for index, label in enumerate(STEPS, 1):
        done, current = index < step, index == step
        dot_bg = BRAND if (done or current) else "#e5e7eb"
        dot_fg = "#ffffff" if (done or current) else "#6b7280"
        mark = "&#10003;" if done else str(index)
        weight = "700" if current else "400"
        colour = "#111827" if (done or current) else "#9ca3af"
        cells.append(
            f'<td align="center" style="width:{100 // len(STEPS)}%;padding:0 2px;">'
            f'<div style="width:26px;height:26px;line-height:26px;border-radius:13px;background:{dot_bg};color:{dot_fg};'
            f'font-size:12px;font-weight:700;margin:0 auto;">{mark}</div>'
            f'<div style="margin-top:6px;font-size:11px;font-weight:{weight};color:{colour};">{escape(label)}</div></td>'
        )
    return f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="margin:0 0 22px;"><tr>{"".join(cells)}</tr></table>'


def tracker_text(step: int) -> str:
    return " > ".join(f"[{label}]" if i == step else label for i, label in enumerate(STEPS, 1))


def button(label: str, url: str) -> str:
    return (f'<p style="margin:22px 0 8px;"><a href="{escape(url, quote=True)}" style="display:inline-block;background:{BRAND};'
            f'color:#ffffff;text-decoration:none;font-weight:700;font-size:15px;padding:12px 22px;border-radius:8px;">{escape(label)}</a></p>')


def detail_rows(rows: list[tuple[str, str]]) -> str:
    """Label/value table. Values are escaped here, so callers pass plain text."""
    body = "".join(
        f'<tr><td style="padding:9px 0;width:104px;font-size:13px;color:#6b7280;vertical-align:top;">{escape(label)}</td>'
        f'<td style="padding:9px 0;font-size:15px;color:#111827;font-weight:600;">{escape(value)}</td></tr>'
        for label, value in rows
    )
    return f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="margin:6px 0 4px;">{body}</table>'


def _contact_html() -> str:
    parts = [escape(settings.estate360_agent_name)]
    phone = settings.estate360_agent_phone.strip()
    for value, href in ((settings.estate360_agent_email.strip(), "mailto:" + settings.estate360_agent_email.strip()),
                        (phone, "tel:" + "".join(c for c in phone if c.isdigit() or c == "+"))):
        if value:
            parts.append(f'<a href="{escape(href, quote=True)}" style="color:{BRAND};">{escape(value)}</a>')
    return "<br>".join(parts)


def render_email(*, step: int, subject: str, kicker: str, heading: str, body_html: str, preheader: str = "") -> str:
    """The full HTML document. `body_html` is trusted markup built by the caller (escape its own values)."""
    company = escape(settings.estate360_company_name)
    return f'''<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>{escape(subject)}</title></head>
<body style="margin:0;background:#f3f4f6;font-family:Arial,Helvetica,sans-serif;">
<div style="display:none;max-height:0;overflow:hidden;">{escape(preheader)}</div>
<table role="presentation" width="100%" cellpadding="0" cellspacing="0"><tr><td align="center" style="padding:24px 12px;">
<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="max-width:560px;background:#ffffff;">
<tr><td style="padding:22px 24px;background:{BRAND};color:#ffffff;font-size:18px;font-weight:700;">{company}</td></tr>
<tr><td style="padding:26px 24px;overflow-wrap:anywhere;">
{tracker(step)}
<p style="margin:0 0 8px;font-size:12px;color:{BRAND};font-weight:700;text-transform:uppercase;">{escape(kicker)}</p>
<h1 style="margin:0 0 16px;font-size:24px;color:#111827;">{escape(heading)}</h1>
{body_html}
<p style="font-size:14px;line-height:1.7;color:#374151;margin-top:24px;">Warm regards,<br><strong>{_contact_html()}</strong><br>{company}</p>
<!--rera--></td></tr></table></td></tr></table></body></html>'''
