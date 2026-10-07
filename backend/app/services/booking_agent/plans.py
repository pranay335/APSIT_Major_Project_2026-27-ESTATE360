"""Payment-plan templates — pure functions, no I/O.

These are GENERIC TEMPLATES, not a real construction schedule: the system has
no construction-progress data, so the stages carry neutral names ("Stage 2")
and fixed day offsets. A real developer replaces them with their own plan.
The booking amount percentage comes from settings.
"""
from datetime import date, timedelta

# plan -> [(share of the BALANCE after the booking amount, days after booking), ...]
PLANS: dict[str, list[tuple[float, int]]] = {
    "DownPayment": [(100, 45)],
    "CLP": [(25, 60), (25, 150), (25, 240), (25, 330)],
    "Flexi": [(40, 30), (60, 120)],
}

PLAN_LABELS = {
    "DownPayment": "Down payment — the balance in one instalment",
    "CLP": "Construction-linked — the balance in four stages",
    "Flexi": "Flexi — the balance in two instalments",
}


def build_schedule(total: float, plan: str, booking_pct: float, start: date) -> tuple[float, list[dict]]:
    """(booking amount, installments). Installments sum exactly to the balance —
    the last one absorbs rounding."""
    if plan not in PLANS:
        raise ValueError(f"Unknown payment plan {plan!r}")
    booking_amount = round(total * booking_pct / 100, 2)
    balance = round(total - booking_amount, 2)
    steps = PLANS[plan]
    rows: list[dict] = []
    paid_so_far = 0.0
    for i, (share, days) in enumerate(steps, start=1):
        amount = round(balance - paid_so_far, 2) if i == len(steps) else round(balance * share / 100, 2)
        paid_so_far += amount
        label = "Balance" if plan == "DownPayment" else (f"Stage {i}" if plan == "CLP" else f"Instalment {i}")
        rows.append({"due_date": start + timedelta(days=days), "amount_due": amount, "trigger_event": label})
    return booking_amount, rows
