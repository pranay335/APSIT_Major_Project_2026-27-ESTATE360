"""Public lead-portal endpoints — what the page behind an emailed/WhatsApp link calls.

    GET  /portal/{token}          the form to show
    POST /portal/{token}/submit   the lead's answers

These carry no login: the unguessable token IS the credential. They reveal only
the lead's first name and the form itself.
"""
from fastapi import APIRouter, Depends, HTTPException, Response
from motor.motor_asyncio import AsyncIOMotorDatabase

from app.db.mongo import get_db
from app.services.portal import purposes  # noqa: F401  (registers the built-in purposes)
from app.services.visit_agent import purposes as visit_purposes  # noqa: F401
from app.services.quotation_agent import purposes as quotation_purposes  # noqa: F401
from app.services.booking_agent import purposes as booking_purposes  # noqa: F401
from app.services.engagement_agent import purposes as engagement_purposes  # noqa: F401
from app.services.portal import property_selection as property_selection_purpose  # noqa: F401
from app.services.portal.schemas import PortalForm, SubmitIn, SubmitOut
from app.services.portal.service import (
    PortalLinkExpiredError,
    PortalLinkInvalidError,
    PortalLinkUsedError,
    PortalValidationError,
    open_file,
    open_form,
    submit,
)

router = APIRouter()


def _err(status: int, code: str, message: str, **extra) -> HTTPException:
    return HTTPException(status_code=status, detail={"error": {"code": code, "message": message, **extra}})


def _link_problem(e: Exception) -> HTTPException:
    if isinstance(e, PortalLinkExpiredError):
        return _err(410, "link_expired", "This link has expired. Please ask us to send you a new one.")
    if isinstance(e, PortalLinkUsedError):
        return _err(410, "link_used", "This link has already been used. Thank you!")
    return _err(404, "not_found", "This link isn't valid.")


@router.get("/{token}", response_model=PortalForm)
async def get_form(token: str, db: AsyncIOMotorDatabase = Depends(get_db)):
    try:
        return await open_form(db, token)
    except (PortalLinkInvalidError, PortalLinkExpiredError, PortalLinkUsedError) as e:
        raise _link_problem(e)
    except ValueError as e:  # the thing the link refers to is no longer open (closed invitation, expired quotation …)
        raise _err(410, "no_longer_available", str(e))


@router.get("/{token}/file")
async def get_file(token: str, db: AsyncIOMotorDatabase = Depends(get_db)):
    try:
        data, filename, content_type = await open_file(db, token)
    except (PortalLinkInvalidError, PortalLinkExpiredError) as e:
        raise _link_problem(e)
    return Response(content=data, media_type=content_type, headers={"Content-Disposition": f'inline; filename="{filename}"'})


@router.post("/{token}/submit", response_model=SubmitOut)
async def post_submit(token: str, payload: SubmitIn, db: AsyncIOMotorDatabase = Depends(get_db)):
    try:
        return SubmitOut(message=await submit(db, token, payload.answers))
    except (PortalLinkInvalidError, PortalLinkExpiredError, PortalLinkUsedError) as e:
        raise _link_problem(e)
    except PortalValidationError as e:
        raise _err(422, "validation_failed", str(e), fields=e.errors)
    except ValueError as e:  # a handler refusing (e.g. the thing it refers to is no longer applicable)
        raise _err(409, "not_applicable", str(e))
