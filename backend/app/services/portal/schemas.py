"""Lead portal — secure, login-free links that let a lead respond to something
we sent (a follow-up, a visit feedback form, a quotation, a booking form).

The page is described by data (`PortalForm`), so a new kind of link needs only a
backend handler — the one public page renders any form.
"""
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

FieldType = Literal["text", "textarea", "radio", "select", "rating", "number", "date", "checkbox"]


class FieldOption(BaseModel):
    value: str
    label: str


class FormField(BaseModel):
    name: str
    label: str
    type: FieldType = "text"
    required: bool = True
    options: list[FieldOption] = []
    placeholder: str | None = None
    help: str | None = None
    min: float | None = None   # number / rating bounds
    max: float | None = None


class Detail(BaseModel):
    label: str
    value: str
    emphasis: bool = False


class PortalForm(BaseModel):
    purpose: str
    title: str
    description: str | None = None
    lead_first_name: str
    fields: list[FormField]
    details: list[Detail] = []      # read-only facts shown above the form (e.g. a price breakdown)
    file_label: str | None = None   # set when the page offers a download (GET /portal/{token}/file)
    submit_label: str = "Submit"
    company: str = "Vastu Realty"


class SubmitIn(BaseModel):
    answers: dict = Field(default_factory=dict)


class SubmitOut(BaseModel):
    ok: bool = True
    message: str


class PortalLink(BaseModel):
    token: str
    url: str
    expires_at: datetime
