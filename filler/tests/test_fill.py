from pathlib import Path

import pytest
from playwright.async_api import async_playwright

from filler.caption import set_caption
from filler.fill import FormFiller

FIX = Path(__file__).parent / "fixtures"

TALLY = {"kind": "tally", "url": (FIX / "tally_like.html").as_uri(), "allow_submit": False, "inputs": {
    "team_name": {"id": "in-team", "kind": "text", "page": 0, "label": "Team Name"},
    "count": {"id": "in-count", "kind": "dropdown", "page": 0, "label": "Number of Participants"},
    "email": {"id": "in-lemail", "kind": "email", "page": 0, "label": "Email address"},
    "phone": {"id": "in-lphone", "kind": "phone", "page": 0, "label": "Mobile number"},
    "track": {"id": "in-track", "kind": "radio", "page": 0, "label": "Track"},
    "agree": {"id": "in-agree", "kind": "checkbox", "page": 0, "label": "Rules", "option": "I agree to the rules"},
    "m3": {"id": "in-m3name", "kind": "text", "page": 1, "label": "Full Name"},
    "gone": {"id": "in-missing", "kind": "text", "page": 0, "label": "Removed question"},
}}
GOOGLE = {"kind": "google", "url": (FIX / "google_like.html").as_uri(), "allow_submit": True, "inputs": {
    "full_name": {"entry": 1, "kind": "text", "page": 0, "label": "Full name"},
    "year": {"entry": 2, "kind": "radio", "page": 0, "label": "Year of study"},
    "dept": {"entry": 3, "kind": "dropdown", "page": 0, "label": "Department"},
    "dob": {"entry": 4, "kind": "date", "page": 0, "label": "Date of birth"},
}}


@pytest.fixture
async def page():
    async with async_playwright() as p:
        b = await p.chromium.launch(channel="chrome", headless=True)
        pg = await b.new_page()
        yield pg
        await b.close()


def recorder():
    log = []
    async def report(field_id, status, detail=None):
        log.append((field_id, status))
    return log, report


async def test_types_text_email_phone_dropdown(page):
    log, report = recorder()
    f = FormFiller(page, TALLY, report)
    await f.open()
    for fid, v in [("team_name", "Byte Bandits"), ("count", "2"), ("email", "ravi.kumar@gmail.com"),
                   ("phone", "9123456780"), ("track", "Web"), ("agree", "yes")]:
        await f.answer(fid, v)
    assert await page.input_value("#in-team") == "Byte Bandits"
    assert await page.input_value("#in-count") == "2"
    assert await page.input_value("#in-lemail") == "ravi.kumar@gmail.com"
    assert (await page.input_value("#in-lphone")) == "+91 9123456780"
    assert await page.is_checked("input[value=Web]") and await page.is_checked("#in-agree")
    assert ("team_name", "typed") in log and ("agree", "typed") in log


async def test_correction_retypes(page):
    log, report = recorder()
    f = FormFiller(page, TALLY, report)
    await f.open()
    await f.answer("team_name", "Bit Bandits")
    await f.answer("team_name", "Byte Bandits")
    assert await page.input_value("#in-team") == "Byte Bandits"


async def test_missing_input_reports_failed(page):
    log, report = recorder()
    f = FormFiller(page, TALLY, report)
    await f.open()
    await f.answer("gone", "x")
    await f.answer("team_name", "still works")
    assert ("gone", "failed") in log and await page.input_value("#in-team") == "still works"


async def test_multi_page_next(page):
    log, report = recorder()
    f = FormFiller(page, TALLY, report)
    await f.open()
    await f.answer("team_name", "Byte Bandits")
    await f.answer("m3", "Ananya Iyer")  # a page-2 answer: Next is pressed first
    assert await page.is_visible("#in-m3name") and await page.input_value("#in-m3name") == "Ananya Iyer"
    await f.answer("team_name", "Byte Bandits 2")  # correction on page 1: Back, retype
    assert await page.input_value("#in-team") == "Byte Bandits 2" and await page.is_visible("#in-team")


async def test_no_submit_unless_allowed(page):
    log, report = recorder()
    f = FormFiller(page, TALLY, report)
    await f.open()
    await f.answer("m3", "Ananya Iyer")
    assert await f.submit() is False
    assert await page.evaluate("document.body.dataset.submitted") is None and (None, "ready") in log


async def test_submit_when_allowed(page):
    log, report = recorder()
    f = FormFiller(page, {**TALLY, "allow_submit": True}, report)
    await f.open()
    await f.answer("m3", "Ananya Iyer")
    assert await f.submit() is True
    assert await page.evaluate("document.body.dataset.submitted") == "1" and (None, "submitted") in log


async def test_google_like_types(page):
    log, report = recorder()
    f = FormFiller(page, GOOGLE, report)
    await f.open()
    await f.answer("full_name", "Priya Sharma")
    await f.answer("year", "2nd")
    await f.answer("dept", "ECE")
    await f.answer("dob", "2004-03-14")
    assert await page.locator("[role=listitem]").nth(0).locator("input").input_value() == "Priya Sharma"
    assert await page.get_attribute("[aria-label='2nd']", "aria-checked") == "true"
    assert await page.text_content("#dept-val") == "ECE"
    assert await page.locator("input[type=date]").input_value() == "2004-03-14"
    assert await f.submit() is True and await page.evaluate("document.body.dataset.submitted") == "1"


async def test_caption_updates(page):
    await page.goto(TALLY["url"])
    await set_caption(page, caller="IIT Madras se hain", bolo="IIT Madras, sahi hai?", status="Typing: College")
    text = await page.text_content("#bolo-bar")
    assert "IIT Madras se hain" in text and "Typing: College" in text
    await set_caption(page, caller="haan", bolo="Next question", status="")
    assert "Next question" in await page.text_content("#bolo-bar")


BLOCKED = {"kind": "tally", "url": (FIX / "blocked_next.html").as_uri(), "allow_submit": False, "inputs": {
    "name": {"id": "p1-name", "kind": "text", "page": 0, "label": "Name"},
    "city": {"id": "p2-city", "kind": "text", "page": 1, "label": "City"},
}}


async def test_blocked_next_keeps_page_and_reports(page):
    log, report = recorder()
    f = FormFiller(page, BLOCKED, report)
    await f.open()
    await f.answer("name", "Ravi")
    assert await f.answer("city", "Chennai") is False  # a required question on page 1 is empty
    assert ("city", "failed") in log and f.current_page == 0
    assert await f.answer("name", "Ravi Kumar") is True  # still on page 1: later answers keep working
    assert await page.input_value("#p1-name") == "Ravi Kumar"


async def test_missing_radio_question_never_clicks_elsewhere(page):
    log, report = recorder()
    t = {**TALLY, "inputs": {**TALLY["inputs"], "old": {"id": "in-gone", "kind": "radio", "page": 0, "label": "Old"}}}
    f = FormFiller(page, t, report)
    await f.open()
    assert await f.answer("old", "AI") is False
    assert ("old", "failed") in log and not await page.is_checked("input[value=AI]")


async def test_clear_empties_the_box(page):
    log, report = recorder()
    f = FormFiller(page, TALLY, report)
    await f.open()
    await f.answer("team_name", "Byte Bandits")
    await f.clear("team_name")
    assert await page.input_value("#in-team") == "" and ("team_name", "cleared") in log
