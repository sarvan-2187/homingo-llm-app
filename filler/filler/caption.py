"""Slim caption bar on top of the real form: what the caller said, what Bolo said, what is being typed."""

from html import escape

_JS = """(html) => {
  let bar = document.getElementById('bolo-bar');
  if (!bar) {
    bar = document.createElement('div');
    bar.id = 'bolo-bar';
    bar.style.cssText = 'position:fixed;top:0;left:0;right:0;z-index:2147483647;background:#111827;color:#f9fafb;' +
      'font:16px/1.45 system-ui,sans-serif;padding:10px 18px;box-shadow:0 2px 10px rgba(0,0,0,.35)';
    document.body.appendChild(bar);
    document.body.style.paddingTop = '92px';
  }
  bar.innerHTML = html;
}"""


async def set_caption(page, caller: str = "", bolo: str = "", status: str = "") -> None:
    html = (f"<div><b style='color:#5eead4'>Bolo</b>&nbsp; {escape(bolo)}</div>"
            f"<div><b style='color:#fbbf24'>Caller</b>&nbsp; {escape(caller)}</div>"
            f"<div style='font-size:12px;color:#9ca3af;margin-top:3px'>{escape(status)}</div>")
    try:
        await page.evaluate(_JS, html)
    except Exception:  # noqa: BLE001 - a caption must never break the fill (page navigating, closed...)
        pass
