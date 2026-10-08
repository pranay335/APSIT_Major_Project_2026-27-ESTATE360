"""ESTATE360_FORCE_EMAIL_CHANNEL: off keeps consent-based channel choice, on sends everything by email."""
from app.core.config import settings
from app.services.channels.schemas import MessageChannel
from app.services.channels.service import choose_message_channel

WHATSAPP_ONLY = {"consent": {"whatsapp": {"granted": True}}}
BOTH = {"consent": {"whatsapp": {"granted": True}, "email": {"granted": True}}, "email": "a@example.com"}


def test_off_by_default_so_a_lead_without_email_is_reached_on_whatsapp(monkeypatch):
    monkeypatch.setattr(settings, "estate360_force_email_channel", False)
    assert choose_message_channel(WHATSAPP_ONLY) == MessageChannel.WHATSAPP
    assert choose_message_channel({"consent": {}}) is None


def test_on_sends_everything_by_email_even_when_whatsapp_is_consented(monkeypatch):
    monkeypatch.setattr(settings, "estate360_force_email_channel", True)
    assert choose_message_channel(BOTH) == MessageChannel.EMAIL


def test_on_cannot_reach_a_lead_with_no_email_address(monkeypatch):
    monkeypatch.setattr(settings, "estate360_force_email_channel", True)
    assert choose_message_channel(WHATSAPP_ONLY) is None


def test_the_switch_is_off_unless_someone_sets_it():
    assert type(settings).model_fields["estate360_force_email_channel"].default is False
