from bolo.agent import Agent
from bolo.prompts import ASK_LANGUAGE, language_rule
from bolo.schema import load_form
from bolo.session import CallSession

from .fakes import fake_router


def test_hinglish_rule_is_roman_never_devanagari():
    r = language_rule("hi-Latn")
    assert "Hinglish" in r and "Roman" in r and "never Devanagari" in r


def test_english_rule_pins_english():
    r = language_rule("en")
    assert "English" in r and "only" in r


def test_hindi_rule_uses_devanagari():
    assert "Devanagari" in language_rule("hi")


def test_no_rule_before_language_known():
    assert language_rule(None) == ""


def test_every_turn_carries_the_language_rule():
    s = CallSession(load_form("delivery_partner_v1"))
    a = Agent(s, fake_router([]))
    s.set_language("en")
    system, _ = a._context()
    assert "REPLY LANGUAGE" in system and "English" in system
    s.set_language("hi-Latn")
    system, _ = a._context()
    assert "Hinglish" in system


def test_language_menu_offers_hinglish():
    assert "Hinglish" in ASK_LANGUAGE and "4" in ASK_LANGUAGE and "hi-Latn" in ASK_LANGUAGE


def test_every_turn_asks_for_short_replies():
    s = CallSession(load_form("delivery_partner_v1"))
    system, _ = Agent(s, fake_router([]))._context()
    assert "SHORT REPLIES" in system and "15 words" in system
