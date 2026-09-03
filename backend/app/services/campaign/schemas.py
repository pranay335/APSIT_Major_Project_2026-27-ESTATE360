"""Campaign schemas — Database_Design_V1.md §4.1, SRS FR-CAM-001/002."""
from datetime import date, datetime
from enum import Enum

from pydantic import BaseModel, Field, model_validator


class CampaignType(str, Enum):
    PARENT = "parent"
    CHILD = "child"


class SourceType(str, Enum):
    DIGITAL = "digital"
    PORTAL = "portal"
    OFFLINE = "offline"
    REFERRAL = "referral"


class CampaignCreate(BaseModel):
    type: CampaignType
    parent_id: str | None = None  # required if type == child, per FR-CAM-002
    name: str
    source_type: SourceType
    start_date: date
    end_date: date | None = None
    budget: float | None = None
    expected_leads_target: int | None = None

    @model_validator(mode="after")
    def parent_id_required_for_child(self):
        if self.type == CampaignType.CHILD and not self.parent_id:
            raise ValueError("parent_id is required for a Child Campaign (FR-CAM-002)")
        if self.type == CampaignType.PARENT and self.parent_id:
            raise ValueError("A Parent Campaign must not have a parent_id")
        return self


class CampaignOut(BaseModel):
    id: str
    type: CampaignType
    parent_id: str | None = None
    name: str
    source_type: SourceType
    start_date: date
    end_date: date | None = None
    budget: float | None = None
    expected_leads_target: int | None = None
    created_at: datetime
    updated_at: datetime


class CampaignPerformance(BaseModel):
    """FR-CAM-006 — campaign performance dashboard."""
    campaign_id: str
    leads_generated: int
    qualification_rate: float | None = None
    site_visits: int = 0
    bookings: int = 0
    cost_per_lead: float | None = None
