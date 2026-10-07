"""Registry of what a portal link can be for. A purpose says how to build its
form and what to do with the answers; the rest (tokens, expiry, validation, the
public page) is shared."""
from dataclasses import dataclass
from typing import Awaitable, Callable

from app.services.portal.schemas import PortalForm

# (db, link_doc) -> form;  (db, link_doc, validated answers) -> message shown to the lead
BuildForm = Callable[..., Awaitable[PortalForm]]
HandleSubmit = Callable[..., Awaitable[str]]


@dataclass(frozen=True)
class Purpose:
    key: str
    build_form: BuildForm
    handle_submit: HandleSubmit
    single_use: bool = True
    ttl_days: int = 14
    # (db, link_doc) -> (bytes, filename, content_type); lets the page offer a download
    build_file: Callable[..., Awaitable[tuple[bytes, str, str]]] | None = None


_REGISTRY: dict[str, Purpose] = {}


def register_purpose(purpose: Purpose) -> None:
    _REGISTRY[purpose.key] = purpose


def get_purpose(key: str) -> Purpose | None:
    return _REGISTRY.get(key)
