"""Type Bolo's confirmed answers into a real Tally / Google Forms page.

Answers arrive in the order Bolo asks (the form's own order). An answer for a later page presses Next
first; a correction on an earlier page goes Back. Submit is pressed only when the form allows it.
"""

from __future__ import annotations

import re
from typing import Any, Awaitable, Callable

Report = Callable[[str | None, str, str | None], Awaitable[None]]

NEXT = re.compile(r"^\s*(next|continue|aage)\b", re.I)
BACK = re.compile(r"^\s*(back|previous|pichhe)\b", re.I)
SUBMIT = re.compile(r"^\s*(submit|send)\b", re.I)


class FormFiller:
    def __init__(self, page, target: dict[str, Any], report: Report) -> None:
        self.page, self.target, self.report = page, target, report
        self.current_page = 0
        self.blocked = ""

    async def open(self) -> None:
        await self.page.goto(self.target["url"], wait_until="load")
        self.current_page = 0
        await self.report(None, "opened", self.target["url"])

    # ---------- finding things ----------
    def _question(self, spec: dict[str, Any]):
        """Google Forms: the question card that carries this title."""
        return self.page.locator("[role=listitem]").filter(has=self.page.get_by_text(spec["label"], exact=True))

    def _input(self, spec: dict[str, Any]):
        if self.target["kind"] == "tally":
            return self.page.locator(f"[id='{spec['id']}']")
        card = self._question(spec)
        if spec["kind"] == "date":
            return card.locator("input[type=date]")
        return card.locator("input[type=text], input[type=email], input[type=tel], input:not([type]), textarea")

    async def _button(self, pattern: re.Pattern):
        for role in ("button", "link"):
            loc = self.page.get_by_role(role, name=pattern)
            n = await loc.count()
            for i in range(n):
                if await loc.nth(i).is_visible():
                    return loc.nth(i)
        return None

    # ---------- pages ----------
    async def _page_visible(self, page_no: int) -> bool | None:
        """Is a known input of that page on screen? None when the page has no input we can check."""
        for spec in self.target["inputs"].values():
            if spec.get("page", 0) == page_no and spec["kind"] in ("text", "email", "phone", "number", "date",
                                                                    "dropdown"):
                box = self._input(spec)
                try:
                    await box.first.wait_for(state="visible", timeout=2500)
                    return True
                except Exception:  # noqa: BLE001 - not visible in time
                    return False
        return None

    async def _go_to(self, page_no: int) -> bool:
        """Move with Next/Back and check the page really changed (forms refuse Next when a required
        question on the page is empty)."""
        while self.current_page != page_no:
            forward = page_no > self.current_page
            btn = await self._button(NEXT if forward else BACK)
            if btn is None:
                self.blocked = "no Next/Back button found"
                return False
            await btn.click()
            await self.page.wait_for_timeout(400)
            step = self.current_page + (1 if forward else -1)
            if await self._page_visible(step) is False:
                self.blocked = ("the form would not go to the next page (a required question there is empty)"
                                if forward else "the form would not go back")
                return False
            self.current_page = step
            await self.report(None, "page", str(self.current_page))
        return True

    # ---------- typing ----------
    async def answer(self, field_id: str, value: str) -> bool:
        spec = self.target["inputs"].get(field_id)
        if not spec:
            await self.report(field_id, "skipped", "not on the web form")
            return False
        try:
            self.blocked = ""
            if not await self._go_to(spec.get("page", 0)):
                await self.report(field_id, "failed", self.blocked or "could not reach its page")
                return False
            await self._type(spec, str(value))
        except _NotFound:
            await self.report(field_id, "failed", "question not found on the page")
            return False
        except Exception as exc:  # noqa: BLE001 - never let one box stop the call's other answers
            await self.report(field_id, "failed", str(exc)[:160])
            return False
        await self.report(field_id, "typed", None)
        return True

    async def _type(self, spec: dict[str, Any], value: str) -> None:
        kind = spec["kind"]
        if kind == "radio":
            await self._click_option(spec, value)
            return
        if kind == "checkbox":
            box = self.page.locator(f"[id='{spec['id']}']") if self.target["kind"] == "tally" else None
            if box is None or not await box.count():
                box = self.page.get_by_role("checkbox", name=spec.get("option") or spec["label"])
            if not await box.count():
                raise _NotFound()
            want = value.strip().lower() in ("yes", "haan", "true", "agree")
            if await box.first.is_checked() != want:
                await box.first.click()
            return
        if kind == "dropdown" and self.target["kind"] == "google":
            card = self._question(spec)
            if not await card.count():
                raise _NotFound()
            await card.locator("[role=listbox]").first.click()
            await self.page.get_by_role("option", name=value, exact=True).last.click()
            return
        box = self._input(spec)
        if not await box.count():
            raise _NotFound()
        box = box.first
        await box.scroll_into_view_if_needed()
        await self._mark(box, "#f59e0b")
        if kind == "date":
            await box.fill(value)
        elif kind == "dropdown":  # Tally combobox: type the option and pick it
            await box.click()
            await box.fill("")
            await box.press_sequentially(value, delay=40)
            await box.press("Enter")
        elif kind == "phone" and self.target["kind"] == "tally" and re.fullmatch(r"\d{10}", value):
            # Tally's phone box guesses the country from the first digits, so "91..." numbers lose digits.
            # Typing "+91 " first was checked live on a real Tally form; verify and retry once.
            for _ in range(2):
                await self._clear(box)
                await box.press_sequentially("+91 " + value, delay=30)
                if re.sub(r"\D", "", await box.input_value()) == "91" + value:
                    break
            else:
                raise RuntimeError(f"phone box shows {await box.input_value()!r}")
        else:
            await self._clear(box)
            await box.press_sequentially(value, delay=30)
        await self._mark(box, "#10b981")

    async def _click_option(self, spec: dict[str, Any], value: str) -> None:
        scope = self.page.locator(f"[id='{spec['id']}']") if self.target["kind"] == "tally" else self._question(spec)
        if not await scope.count():
            raise _NotFound()  # never search the whole page: the same option text may belong to another question
        radio = scope.get_by_role("radio", name=value, exact=True)
        if not await radio.count():
            radio = scope.get_by_text(value, exact=True)
        if not await radio.count():
            raise _NotFound()
        await radio.first.click()

    @staticmethod
    async def _clear(box) -> None:
        await box.click()
        await box.press("ControlOrMeta+a")
        await box.press("Backspace")
        if await box.input_value():
            await box.fill("")

    @staticmethod
    async def _mark(box, color: str) -> None:
        try:
            await box.evaluate(f"e => {{ e.style.outline = '3px solid {color}'; e.style.outlineOffset = '2px'; }}")
        except Exception:  # noqa: BLE001 - cosmetic only
            pass

    async def clear(self, field_id: str) -> None:
        """The caller took an answer back: empty that box so it is not submitted."""
        spec = self.target["inputs"].get(field_id)
        if not spec or spec["kind"] == "radio":  # a radio choice cannot be unselected
            return
        try:
            if spec["kind"] == "checkbox":
                await self._type(spec, "no")
            elif not (spec["kind"] == "dropdown" and self.target["kind"] == "google"):
                box = self._input(spec)
                if await box.count():
                    await self._clear(box.first)
        except Exception:  # noqa: BLE001 - best effort
            return
        await self.report(field_id, "cleared", None)

    # ---------- submit ----------
    async def submit(self) -> bool:
        if not self.target.get("allow_submit"):
            await self.report(None, "ready", "Submit is off for this form")
            return False
        btn = await self._button(SUBMIT)
        if btn is None:  # the submit button sits on the last page
            for _ in range(10):
                nxt = await self._button(NEXT)
                if nxt is None:
                    break
                await nxt.click()
                await self.page.wait_for_timeout(400)
                self.current_page += 1
            btn = await self._button(SUBMIT)
        if btn is None:
            await self.report(None, "failed", "Submit button not found")
            return False
        await btn.click()
        await self.report(None, "submitted", None)
        return True


class _NotFound(Exception):
    pass
