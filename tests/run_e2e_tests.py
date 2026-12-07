# -*- coding: utf-8 -*-
"""
تست End-to-End برای «جمع‌کنندهٔ کانفیگ» (config-collector.html)
====================================================================

این فایل در پوشهٔ tests کنار config-collector.html است؛ رویش دوبار کلیک کنید.
خودش:
  ۱) اگر لازم باشد کتابخانهٔ Playwright را نصب می‌کند،
  ۲) مرورگر (Edge یا Chrome) را باز می‌کند،
  ۳) سه سناریوی کاربر را مثل یک آدم واقعی اجرا می‌کند (کلیک، تایپ، انتخاب)،
  ۴) در آخر یک گزارش HTML با اسکرین‌شات هر مرحله می‌سازد و بازش می‌کند.

تلگرام و سرورهای کانفیگ «شبیه‌سازی» می‌شوند (Network Mocking) تا نتیجهٔ تست
همیشه یکسان باشد و به اینترنت، فیلترشکن یا وضعیت کانال‌های واقعی بستگی نداشته باشد.

گزینه‌ها (اختیاری، از خط فرمان):
  --headless   بدون نمایش مرورگر
  --fast       بدون مکث بین کارها (برای اجرای سریع)
  --html PATH  مسیر دیگری برای فایل html
"""

import asyncio
import base64
import html as html_lib
import json
import os
import re
import subprocess
import sys
import time
import traceback
import webbrowser
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import unquote, urlparse

# ---------------------------------------------------------------------------
# Console setup (English in console = no broken RTL/encoding on Windows)
# ---------------------------------------------------------------------------
try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

if os.name == "nt":
    os.system("")  # enable ANSI colours in Windows console

GREEN, RED, YELLOW, CYAN, DIM, BOLD, RESET = (
    "\033[92m", "\033[91m", "\033[93m", "\033[96m", "\033[2m", "\033[1m", "\033[0m")

SCRIPT_DIR = Path(__file__).resolve().parent
REPORT_DIR = SCRIPT_DIR / "reports"
ARGS = sys.argv[1:]
HEADLESS = "--headless" in ARGS
FAST = "--fast" in ARGS
SLOW_MO = 0 if FAST else 350


def pause_before_exit(code: int):
    if sys.stdin and sys.stdin.isatty() and "--no-pause" not in ARGS:
        try:
            input("\nPress Enter to close...")
        except EOFError:
            pass
    sys.exit(code)


# ---------------------------------------------------------------------------
# 1) Dependencies
# ---------------------------------------------------------------------------
def ensure_playwright():
    try:
        import playwright  # noqa: F401
        return
    except ImportError:
        pass
    print(f"{CYAN}Installing Playwright (only the first time)...{RESET}")
    cmd = [sys.executable, "-m", "pip", "install", "--disable-pip-version-check", "playwright"]
    result = subprocess.run(cmd)
    if result.returncode != 0:
        result = subprocess.run(cmd + ["--user"])
    if result.returncode != 0:
        print(f"{RED}Could not install Playwright. Check your internet/VPN and run again.{RESET}")
        pause_before_exit(1)
    import importlib
    importlib.invalidate_caches()


def find_html() -> Path:
    if "--html" in ARGS:
        i = ARGS.index("--html")
        if i + 1 < len(ARGS):
            p = Path(ARGS[i + 1]).expanduser().resolve()
            if p.is_file():
                return p
    for folder in (SCRIPT_DIR, SCRIPT_DIR.parent):
        default = folder / "config-collector.html"
        if default.is_file():
            return default
    for folder in (SCRIPT_DIR, SCRIPT_DIR.parent):
        for p in sorted(folder.glob("*.html")):
            try:
                if 'id="fetchBtn"' in p.read_text(encoding="utf-8", errors="ignore"):
                    return p
            except OSError:
                continue
    print(f"{RED}config-collector.html was not found (looked in {SCRIPT_DIR} and its parent).{RESET}")
    pause_before_exit(1)


# ---------------------------------------------------------------------------
# 2) Fake Telegram + fake config servers (deterministic test data)
# ---------------------------------------------------------------------------
MOCK_DOMAIN = ".e2e-mock.net"

LINK_GERMANY = ("vless://3f1c2a9e-1111-4bbb-8ccc-0123456789ab@fast-de" + MOCK_DOMAIN +
                ":443?encryption=none&security=reality&sni=www.speedtest.net&type=tcp#Germany%20Fast")
LINK_NETHERLANDS = ("vless://7a8b9c0d-2222-4eee-9fff-abcdefabcdef@fast-nl" + MOCK_DOMAIN +
                    ":443?security=tls&type=ws#Netherlands")
LINK_DEAD = "vless://aaaa1111-bbbb@dead-us" + MOCK_DOMAIN + ":2053?security=tls&type=ws#Dead%20Server"
LINK_TURKEY = "vless://cccc2222-dddd@slow-tr" + MOCK_DOMAIN + ":8080?security=none&type=tcp#Turkey%20Slow"
LINK_SS = "ss://Y2hhY2hhMjAtaWV0Zi1wb2x5MTMwNTpwYXNzd29yZA@ss-nl" + MOCK_DOMAIN + ":8388#Shadowsocks%20NL"
LINK_HY2 = "hysteria2://secret@hy-fi" + MOCK_DOMAIN + ":8443?sni=hy-fi" + MOCK_DOMAIN + "#Hysteria%20FI"
_VMESS_JSON = {"v": "2", "ps": "France vmess", "add": "fast-fr" + MOCK_DOMAIN, "port": "443",
               "id": "5e6f7a8b-3333-4ccc-8ddd-0123456789ab", "net": "ws", "tls": "tls"}
LINK_VMESS = "vmess://" + base64.b64encode(json.dumps(_VMESS_JSON).encode()).decode()
LINK_TROJAN = "trojan://pass123@fast-tr2" + MOCK_DOMAIN + ":443?sni=a.com#Trojan%20Fast"

OK_LINKS = {LINK_GERMANY, LINK_NETHERLANDS, LINK_TURKEY, LINK_VMESS}


def _attr(s: str) -> str:
    return html_lib.escape(s, quote=True)


# channel -> list of (message_id, minutes_ago, inner_html)
CHANNELS = {
    "e2e_configs": [
        (106, 10, f"🔥 کانفیگ جدید<br/><code>{_attr(LINK_GERMANY)}</code><br/>@e2e_configs"),
        (105, 20, f"{_attr(LINK_SS)}<br/><br/>{_attr(LINK_HY2)}"),
        (104, 30, f"<code>{_attr(LINK_VMESS)}</code><br/>{_attr(LINK_TROJAN)}"),
        (103, 40, f"<code>{_attr(LINK_DEAD)}</code>کانفیگ امروز"),
        (102, 50, "سلام دوستان، سرورها آپدیت شد ✅"),
        (101, 60, f"{_attr(LINK_TURKEY)}"),
    ],
    "e2e_more": [
        (202, 15, f"<code>{_attr(LINK_NETHERLANDS)}</code>"),
        (201, 90, f"تکراری:<br/><code>{_attr(LINK_GERMANY)}</code>"),
    ],
}
PRIVATE_CHANNELS = {"e2e_private"}


class MockNetwork:
    def __init__(self):
        self.telegram_requests = 0
        self.pending = 0
        self.offline = False  # True = اینترنت/سرویس واسط قطع است
        self.now = datetime.now(timezone.utc)

    def channel_page(self, channel: str, before):
        msgs = CHANNELS.get(channel, [])
        if before:
            msgs = [m for m in msgs if m[0] < int(before)]
        parts = []
        for mid, mins, inner in sorted(msgs, key=lambda m: m[0])[-20:]:
            dt = (self.now - timedelta(minutes=mins)).isoformat()
            parts.append(
                f'<div class="tgme_widget_message_wrap js-widget_message_wrap">'
                f'<div class="tgme_widget_message js-widget_message" data-post="{channel}/{mid}">'
                f'<div class="tgme_widget_message_text js-message_text" dir="auto">{inner}</div>'
                f'<a class="tgme_widget_message_date" href="https://t.me/{channel}/{mid}">'
                f'<time datetime="{dt}" class="time">00:00</time></a></div></div>')
        return ('<html><body><div class="tgme_channel_info">channel</div>'
                f'<section class="tgme_channel_history">{"".join(parts)}</section></body></html>')

    async def handle(self, route):
        url = route.request.url
        if url.startswith(("file:", "data:", "blob:")):
            await route.continue_()
            return
        host = (urlparse(url).hostname or "").lower()

        # every CORS service the page uses carries the t.me/s/... address inside its URL
        match = re.search(r"https://t\.me/s/([A-Za-z0-9_]+)(?:\?before=(\d+))?", unquote(url))
        if match and host != "t.me":
            self.telegram_requests += 1
            if self.offline:
                await route.abort("internetdisconnected")
                return
            channel, before = match.group(1), match.group(2)
            body = ('<html><body><div class="tgme_page">not public</div></body></html>'
                    if channel in PRIVATE_CHANNELS else self.channel_page(channel, before))
            await route.fulfill(status=200, body=body, headers={
                "Access-Control-Allow-Origin": "*", "Content-Type": "text/html; charset=utf-8"})
            return

        if host.endswith(MOCK_DOMAIN):
            self.pending += 1
            try:
                if host.startswith("fast-"):      # healthy & fast  (~120 ms)
                    await asyncio.sleep(0.12)
                    await route.abort("connectionrefused")
                elif host.startswith("slow-"):    # healthy but slow (~600 ms)
                    await asyncio.sleep(0.6)
                    await route.fulfill(status=400, body="")
                else:                             # dead / silent servers
                    await asyncio.sleep(3.0)
                    await route.abort("timedout")
            except Exception:
                pass  # the page already gave up on this request
            finally:
                self.pending -= 1
            return

        await route.abort()  # nothing else may leave the test

    async def settle(self):
        for _ in range(60):
            if self.pending <= 0:
                return
            await asyncio.sleep(0.1)


# ---------------------------------------------------------------------------
# 3) Tiny test framework with steps + screenshots
# ---------------------------------------------------------------------------
FA_DIGITS = str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789")


def fa_int(text: str) -> int:
    digits = re.sub(r"[^0-9]", "", (text or "").translate(FA_DIGITS))
    return int(digits) if digits else -1


class StepFailed(Exception):
    pass


def check(condition, message: str):
    if not condition:
        raise StepFailed(message)


class Scenario:
    def __init__(self, number, title_fa, title_en, story_fa, device):
        self.number, self.title_fa, self.title_en = number, title_fa, title_en
        self.story_fa, self.device = story_fa, device
        self.steps = []
        self.passed = True
        self.seconds = 0.0
        self.page = None

    async def step(self, title_fa, title_en, action):
        index = len(self.steps) + 1
        record = {"title": title_fa, "ok": None, "detail": "", "shot": None}
        self.steps.append(record)
        if not self.passed:
            record["detail"] = "اجرا نشد (مرحلهٔ قبل رد شد)"
            print(f"   {DIM}[SKIP] {index}. {title_en}{RESET}")
            return
        try:
            detail = await action()
            record["ok"] = True
            record["detail"] = detail or ""
            print(f"   {GREEN}[PASS]{RESET} {index}. {title_en}")
        except Exception as exc:  # noqa: BLE001
            record["ok"] = False
            self.passed = False
            msg = str(exc) if isinstance(exc, StepFailed) else f"{type(exc).__name__}: {exc}"
            record["detail"] = msg.splitlines()[0][:400]
            print(f"   {RED}[FAIL]{RESET} {index}. {title_en}\n          {RED}{record['detail']}{RESET}")
        if self.page is not None:
            name = f"e2e_s{self.number}_step{index}.png"
            try:
                await self.page.screenshot(path=str(REPORT_DIR / name))
                record["shot"] = name
            except Exception:
                pass


async def wait_idle(page, timeout=30000):
    """صبر تا وقتی دریافت و تست تمام شود (هیچ دکمه‌ای در حالت لودینگ نباشد)."""
    await page.wait_for_function(
        """() => {
            const f = document.querySelector('#fetchBtn'), t = document.querySelector('#testBtn');
            return f && t && !f.disabled && !f.classList.contains('loading') && !t.classList.contains('loading');
        }""",
        timeout=timeout)


async def toast_text(page, expected: str, timeout=4000):
    from playwright.async_api import expect
    await expect(page.locator("#toast")).to_contain_text(expected, timeout=timeout)


async def stat_count(page, key: str) -> int:
    loc = page.locator(f'.stat[data-filter="{key}"] .num')
    if await loc.count() == 0:
        return -1
    return fa_int(await loc.first.inner_text())


async def row_for(page, title: str):
    return page.locator(".result", has=page.locator(".r-title", has_text=title))


async def visible_links(page):
    return [t.strip() for t in await page.locator(".result .r-link").all_inner_texts()]


# clipboard stand-in, so the real clipboard of the presenter's computer is not touched
CLIPBOARD_STUB = """
(() => {
  window.__copied = [];
  const fake = {
    writeText: (t) => { window.__copied.push(String(t)); return Promise.resolve(); },
    readText: () => Promise.resolve(window.__copied.length ? window.__copied[window.__copied.length - 1] : ""),
  };
  try { Object.defineProperty(Navigator.prototype, 'clipboard', { get: () => fake, configurable: true }); } catch (e) {}
})();
"""


async def last_clipboard(page) -> str:
    return await page.evaluate("window.__copied.length ? window.__copied[window.__copied.length - 1] : ''")


# ---------------------------------------------------------------------------
# 4) The three scenarios
# ---------------------------------------------------------------------------
async def scenario_1(page, sc, mock):
    """افزودن کانال‌ها و دریافت کانفیگ‌ها"""
    from playwright.async_api import expect

    async def s1():
        await expect(page.locator("h1")).to_contain_text("جمع‌کنندهٔ کانفیگ")
        await expect(page.locator("#emptyText")).to_contain_text("کانال‌ها را اضافه کنید")
        check(fa_int(await page.locator("#channelCount").inner_text()) == 0, "لیست کانال‌ها باید خالی باشد")
        return "صفحه باز شد و پیام راهنما برای کاربر جدید نمایش داده شد."
    await sc.step("باز کردن صفحه برای اولین بار", "Open the page for the first time", s1)

    async def s2():
        await page.fill("#channelInput", "@e2e_configs https://t.me/e2e_more t.me/s/e2e_private")
        await page.click("#addForm button[type=submit]")
        await toast_text(page, "۳ کانال اضافه شد")
        names = [n.strip() for n in await page.locator("#channelList .ch-name").all_inner_texts()]
        check(names == ["@e2e_configs", "@e2e_more", "@e2e_private"], f"نام کانال‌ها درست نرمال نشد: {names}")
        return "سه کانال با سه فرمت مختلف (@نام، لینک کامل، t.me/s/) یکجا اضافه و یکسان‌سازی شدند."
    await sc.step("افزودن سه کانال با فرمت‌های مختلف", "Add three channels in different formats", s2)

    async def s3():
        await page.fill("#channelInput", "ab")
        await page.click("#addForm button[type=submit]")
        await toast_text(page, "نام نامعتبر")
        await page.fill("#channelInput", "@E2E_CONFIGS")
        await page.click("#addForm button[type=submit]")
        await toast_text(page, "قبلاً اضافه شده")
        check(await page.locator("#channelList li").count() == 3, "نباید کانال اضافه‌ای ساخته شود")
        await page.fill("#channelInput", "")
        return "نام کوتاه/نامعتبر رد شد و کانال تکراری (حتی با حروف بزرگ) دوباره اضافه نشد."
    await sc.step("ورودی نامعتبر و تکراری", "Reject invalid and duplicate channel", s3)

    async def s4():
        await page.select_option("#limitInput", "5")
        await page.uncheck("#autoTestInput")
        await page.click("#fetchBtn")
        await wait_idle(page)
        counts = {k: await stat_count(page, k) for k in ("all", "vless", "vmess", "ss", "hysteria2")}
        expected = {"all": 6, "vless": 3, "vmess": 1, "ss": 1, "hysteria2": 1}
        check(counts == expected, f"تعداد کانفیگ‌ها اشتباه است: {counts} (انتظار: {expected})")
        await expect(page.locator("#statusLine")).to_contain_text("۱ تکراری حذف شد")
        return "با «۵ پیام آخر»: ۶ کانفیگ (vless=۳، vmess=۱، ss=۱، hysteria2=۱) و ۱ تکراری حذف شد."
    await sc.step("انتخاب «۵ پیام» و دریافت کانفیگ‌ها", "Choose 5 messages and fetch configs", s4)

    async def s5():
        links = await visible_links(page)
        ss_links = [l for l in links if l.startswith("ss://")]
        check(len(ss_links) == 1, f"باید دقیقاً یک لینک ss باشد، پیدا شد: {len(ss_links)}")
        vmess_rows = page.locator(".result", has=page.locator(".badge", has_text="vmess"))
        check(await vmess_rows.count() == 1, "لینک vmess باید با برچسب vmess نمایش داده شود")
        check((await vmess_rows.first.locator(".r-title").inner_text()).strip() == "France vmess",
              "نام کانفیگ vmess از داخل لینک خوانده نشد")
        check(not any("trojan://" in l for l in links), "trojan در عبارت‌های پیش‌فرض نیست و نباید جدا شود")
        check(not any("Turkey" in l for l in links), "پیام ششم (قدیمی‌تر از ۵ پیام آخر) نباید خوانده شود")
        check(all("کانفیگ" not in l for l in links), "متن فارسی بعد از لینک نباید به لینک بچسبد")
        return "vmess با ss اشتباه نشد، نام کانفیگ استخراج شد، پیام ششم خوانده نشد و متن اضافه به لینک نچسبید."
    await sc.step("درستی استخراج لینک‌ها", "Links are extracted correctly", s5)

    async def s6():
        private = page.locator("#channelList li", has_text="e2e_private")
        await expect(private.locator(".ch-meta.err")).to_contain_text("کانال پیدا نشد یا عمومی نیست")
        for name in ("e2e_configs", "e2e_more"):
            ok_dot = page.locator("#channelList li", has_text=name).locator(".ch-dot.ok")
            check(await ok_dot.count() == 1, f"کانال {name} باید سبز (موفق) باشد")
        return "کانال خصوصی با پیام خطای واضح مشخص شد و دو کانال دیگر موفق بودند."
    await sc.step("نمایش خطای کانال خصوصی", "Private channel shows a clear error", s6)

    async def s7():
        await page.select_option("#limitInput", "20")
        await page.click("#fetchBtn")
        await wait_idle(page)
        check(await stat_count(page, "all") == 7, "با ۲۰ پیام باید ۷ کانفیگ پیدا شود")
        check(await stat_count(page, "vless") == 4, "با ۲۰ پیام باید ۴ vless پیدا شود")
        await expect(await row_for(page, "Turkey Slow")).to_have_count(1)
        return "با «۲۰ پیام» پیام قدیمی‌تر هم خوانده شد و کانفیگ Turkey اضافه شد (۷ کانفیگ)."
    await sc.step("تغییر به «۲۰ پیام» و دریافت دوباره", "Switch to 20 messages and fetch again", s7)

    async def s7b():
        item = page.locator("#channelList li", has_text="e2e_more")
        await item.locator("[data-remove]").click()
        await toast_text(page, "کانال و ۱ کانفیگ آن حذف شد")
        check(await page.locator("#channelList li").count() == 2, "باید ۲ کانال بماند")
        check(await stat_count(page, "all") == 6, "کانفیگ‌های کانال حذف‌شده باید از نتایج پاک شوند")
        await expect(await row_for(page, "Netherlands")).to_have_count(0)
        return "با حذف کانال e2e_more، کانفیگ مخصوص آن (Netherlands) هم از نتایج پاک شد (۷ ← ۶)."
    await sc.step("حذف یک کانال", "Remove a channel together with its configs", s7b)

    async def s8():
        await page.reload()
        await page.wait_for_selector("#channelList li")
        check(await page.locator("#channelList li").count() == 2, "کانال‌ها بعد از رفرش باید بمانند")
        check(await stat_count(page, "all") == 6, "نتایج بعد از رفرش باید بمانند")
        check(await page.locator("#limitInput").input_value() == "20", "تنظیم «۲۰ پیام» باید ذخیره شده باشد")
        return "بعد از بستن و باز کردن صفحه، کانال‌ها، تنظیمات و نتایج سر جایشان بودند."
    await sc.step("ذخیره ماندن اطلاعات بعد از رفرش", "Data is kept after reload", s8)


async def scenario_2(page, sc, mock):
    """تست سلامت کانفیگ‌ها، فیلتر و خروجی"""
    from playwright.async_api import expect

    async def s1():
        await page.fill("#channelInput", "e2e_configs e2e_more")
        await page.click("#addForm button[type=submit]")
        await page.select_option("#limitInput", "20")
        await page.select_option("#timeoutInput", "2000")
        check(await page.is_checked("#autoTestInput"), "تست خودکار باید به‌صورت پیش‌فرض روشن باشد")
        await page.click("#fetchBtn")
        await wait_idle(page)
        await expect(page.locator("#statusLine")).to_contain_text("تست:")
        check(await stat_count(page, "all") == 7, "باید ۷ کانفیگ دریافت شود")
        return "بعد از دریافت، هر ۷ کانفیگ به‌صورت خودکار تست شدند."
    await sc.step("دریافت و تست خودکار کانفیگ‌ها", "Fetch and auto-test configs", s1)

    async def s2():
        de = (await row_for(page, "Germany Fast")).locator(".ping")
        await expect(de).to_have_class(re.compile(r"\bgood\b"))
        await expect(de).to_contain_text("ms")
        tr = (await row_for(page, "Turkey Slow")).locator(".ping")
        await expect(tr).to_have_class(re.compile(r"\bmid\b"))
        await expect((await row_for(page, "Dead Server")).locator(".ping")).to_contain_text("پاسخ نداد")
        await expect((await row_for(page, "Shadowsocks NL")).locator(".ping")).to_contain_text("نامعلوم")
        await expect((await row_for(page, "Hysteria FI")).locator(".ping")).to_contain_text("تست ممکن نیست")
        await expect(page.locator('.stat[data-filter="all"] .sub')).to_contain_text("۴ سالم")
        return "سرور سریع سبز، سرور کند زرد، سرور خاموش «پاسخ نداد»، ss «نامعلوم» و hysteria2 «تست ممکن نیست»."
    await sc.step("نمایش درست نتیجهٔ تست هر کانفیگ", "Each config shows the right test result", s2)

    async def s3():
        await page.select_option("#sortInput", "ping")
        await page.click("#okOnlyBtn")
        await expect(page.locator("#okOnlyBtn")).to_have_class(re.compile(r"\bon\b"))
        rows = page.locator(".result")
        await expect(rows).to_have_count(4)
        pings = [fa_int(t) for t in await page.locator(".result .ping .ms").all_inner_texts()]
        check(len(pings) == 4, f"همهٔ ردیف‌ها باید پینگ داشته باشند: {pings}")
        check(pings == sorted(pings), f"ترتیب پینگ‌ها صعودی نیست: {pings}")
        check(set(await visible_links(page)) == OK_LINKS, "فقط کانفیگ‌های سالم باید نمایش داده شوند")
        last_title = (await rows.last.locator(".r-title").inner_text()).strip()
        check(last_title == "Turkey Slow", f"کندترین سرور باید آخر باشد، ولی «{last_title}» است")
        return f"با «فقط سالم‌ها» و «کمترین پینگ»: ۴ کانفیگ به ترتیب پینگ ({pings} میلی‌ثانیه)."
    await sc.step("فیلتر «فقط سالم‌ها» و مرتب‌سازی با پینگ", "Healthy-only filter and sort by ping", s3)

    async def s4():
        await page.fill("#searchInput", "Turkey")
        await expect(page.locator(".result")).to_have_count(1)
        await page.fill("#searchInput", "")
        await expect(page.locator(".result")).to_have_count(4)
        return "جستجوی «Turkey» فقط همان کانفیگ را نشان داد و با پاک کردن جستجو لیست برگشت."
    await sc.step("جستجو در نتایج", "Search in results", s4)

    async def s5():
        await page.click("#copyAllBtn")
        await toast_text(page, "۴ لینک کپی شد")
        copied = [l for l in (await last_clipboard(page)).split("\n") if l]
        check(set(copied) == OK_LINKS and len(copied) == 4, f"محتوای کپی‌شده درست نیست ({len(copied)} خط)")
        return "«کپی همه» دقیقاً ۴ لینک سالم را کپی کرد."
    await sc.step("کپی همهٔ کانفیگ‌های سالم", "Copy all healthy configs", s5)

    async def s6():
        async with page.expect_download() as info:
            await page.click("#downloadBtn")
        download = await info.value
        check(download.suggested_filename == "configs-all-ok.txt",
              f"نام فایل اشتباه است: {download.suggested_filename}")
        path = await download.path()
        lines = [l for l in Path(path).read_text(encoding="utf-8").splitlines() if l]
        check(set(lines) == OK_LINKS and len(lines) == 4, f"محتوای فایل دانلودی درست نیست ({len(lines)} خط)")
        return "فایل configs-all-ok.txt با همان ۴ لینک سالم دانلود شد."
    await sc.step("دانلود فایل متنی", "Download the configs as a text file", s6)

    async def s7():
        row = page.locator(".result").first
        expected = (await row.locator(".r-link").inner_text()).strip()
        button = row.locator(".copy-btn")
        await button.click()
        await expect(button).to_contain_text("کپی شد")
        check(await last_clipboard(page) == expected, "لینک کپی‌شده با لینک همان ردیف یکی نیست")
        return "دکمهٔ «کپی» هر ردیف، لینک همان کانفیگ را کپی کرد و «کپی شد» نشان داد."
    await sc.step("کپی یک کانفیگ تکی", "Copy a single config", s7)

    async def s8():
        mock.offline = True
        await page.click("#fetchBtn")
        await wait_idle(page)
        await toast_text(page, "نتایج قبلی نگه داشته شد")
        check(await stat_count(page, "all") == 7, "نتایج قبلی نباید پاک شوند")
        errors = page.locator("#channelList .ch-meta.err")
        await expect(errors).to_have_count(2)
        await expect(errors.first).to_contain_text("عیب‌یابی اتصال")
        mock.offline = False
        return "با قطع اینترنت، کنار کانال‌ها خطا و راهنمای «عیب‌یابی اتصال» آمد و ۷ کانفیگ قبلی حفظ شدند."
    await sc.step("قطع شدن اینترنت هنگام دریافت", "Internet drops during fetch", s8)


async def scenario_3(page, sc, mock):
    """مدیریت عبارت‌های جستجو روی موبایل"""
    from playwright.async_api import expect

    async def chips():
        texts = await page.locator("#protoList .proto-chip").all_inner_texts()
        return [t.strip() for t in texts]

    async def s1():
        await expect(page.locator("#protoCard")).to_be_visible()
        got = await chips()
        check(got == ["vless://", "vmess://", "ss://", "hysteria2://"], f"عبارت‌های پیش‌فرض اشتباه است: {got}")
        width = await page.evaluate("document.documentElement.scrollWidth")
        check(width <= 392, f"صفحه در موبایل اسکرول افقی دارد (عرض {width})")
        return "در اندازهٔ گوشی، صفحه بدون اسکرول افقی باز شد و ۴ عبارت پیش‌فرض نمایش داده شد."
    await sc.step("باز کردن صفحه روی گوشی", "Open the page on a phone screen", s1)

    async def s2():
        await page.fill("#channelInput", "e2e_configs")
        await page.click("#addForm button[type=submit]")
        await page.select_option("#limitInput", "20")
        await page.uncheck("#autoTestInput")
        await page.click("#fetchBtn")
        await wait_idle(page)
        check(await stat_count(page, "all") == 6, "باید ۶ کانفیگ دریافت شود")
        check(await stat_count(page, "trojan") == -1, "هنوز نباید کارت trojan وجود داشته باشد")
        return "کانال اضافه و دریافت شد؛ ۶ کانفیگ، بدون trojan."
    await sc.step("دریافت کانفیگ‌ها روی موبایل", "Fetch configs on mobile", s2)

    async def s3():
        before = mock.telegram_requests
        await page.fill("#protoInput", "trojan://")
        await page.click("#protoForm button[type=submit]")
        await toast_text(page, "عبارت اضافه شد")
        check("trojan://" in await chips(), "برچسب trojan:// باید اضافه شود")
        check(await stat_count(page, "trojan") == 1, "باید ۱ کانفیگ trojan پیدا شود")
        check(mock.telegram_requests == before, "برای اعمال عبارت جدید نباید دوباره از تلگرام دریافت شود")
        return "با افزودن trojan:// همان لحظه ۱ کانفیگ trojan پیدا شد، بدون دریافت دوباره از تلگرام."
    await sc.step("افزودن عبارت جدید trojan://", "Add a new prefix: trojan://", s3)

    async def s4():
        await page.click('#protoList [data-proto-remove="ss"]')
        await toast_text(page, "ss:// حذف شد")
        check("ss://" not in await chips(), "برچسب ss:// باید حذف شود")
        check(await stat_count(page, "ss") == -1, "کارت ss باید حذف شود")
        check(not any(l.startswith("ss://") for l in await visible_links(page)), "هیچ لینک ss نباید بماند")
        check(await stat_count(page, "all") == 6, "۶ = ۶ قبلی - ۱ ss + ۱ trojan")
        return "با × روی ss:// همهٔ لینک‌های ss از نتایج و آمار حذف شدند."
    await sc.step("حذف عبارت ss://", "Remove the ss:// prefix", s4)

    async def s5():
        await page.fill("#protoInput", "123")
        await page.click("#protoForm button[type=submit]")
        await toast_text(page, "عبارت نامعتبر")
        await page.fill("#protoInput", "VLESS://")
        await page.click("#protoForm button[type=submit]")
        await toast_text(page, "قبلاً اضافه شده")
        check(len(await chips()) == 4, "تعداد عبارت‌ها نباید عوض شود")
        await page.fill("#protoInput", "")
        return "عبارت نامعتبر (123) و تکراری (VLESS:// با حروف بزرگ) پذیرفته نشدند."
    await sc.step("جلوگیری از عبارت نامعتبر و تکراری", "Reject invalid and duplicate prefixes", s5)

    async def s6():
        await page.click('.stat[data-filter="trojan"]')
        await expect(page.locator(".result")).to_have_count(1)
        await expect(page.locator(".result .badge")).to_have_text("trojan")
        await page.click('.stat[data-filter="all"]')
        await expect(page.locator(".result")).to_have_count(6)
        return "با لمس کارت trojan فقط کانفیگ trojan ماند و با «همه» لیست کامل برگشت."
    await sc.step("فیلتر با کارت trojan", "Filter by tapping the trojan card", s6)

    async def s7():
        await page.reload()
        await page.wait_for_selector("#protoList .proto-chip")
        got = await chips()
        check(got == ["vless://", "vmess://", "hysteria2://", "trojan://"], f"عبارت‌ها ذخیره نشدند: {got}")
        check(await stat_count(page, "trojan") == 1, "نتیجهٔ trojan بعد از رفرش باید بماند")
        return "بعد از رفرش، عبارت‌های جدید (با trojan و بدون ss) و نتایج ذخیره مانده بودند."
    await sc.step("ذخیره ماندن عبارت‌ها بعد از رفرش", "Prefixes are kept after reload", s7)


SCENARIOS = [
    (scenario_1, "افزودن کانال‌ها و دریافت کانفیگ‌ها", "Add channels and fetch configs",
     "کاربر برای اولین بار سایت را باز می‌کند، چند کانال تلگرام را با فرمت‌های مختلف اضافه می‌کند، "
     "تعداد پیام‌ها را روی «۵ پیام» می‌گذارد و کانفیگ‌ها را دریافت می‌کند. انتظار دارد فقط لینک‌های "
     "درست جدا شوند، تکراری‌ها حذف شوند، کانال خصوصی خطا بدهد، با حذف کانال کانفیگ‌هایش هم پاک شوند و همه‌چیز بعد از رفرش بماند.", "desktop"),
    (scenario_2, "تست سلامت کانفیگ‌ها، فیلتر و خروجی گرفتن", "Test configs, filter and export",
     "کاربر کانفیگ‌ها را دریافت می‌کند و می‌خواهد بداند کدام سالم‌اند. انتظار دارد هر کانفیگ خودکار "
     "تست شود، سالم‌ها پینگ بگیرند، بتواند فقط سالم‌ها را به ترتیب پینگ ببیند، جستجو کند و آن‌ها را "
     "کپی یا به‌صورت فایل دانلود کند. اگر اینترنت وسط کار قطع شد، نتایج قبلی‌اش نباید از بین برود.", "desktop"),
    (scenario_3, "مدیریت عبارت‌های جستجو روی موبایل", "Manage search prefixes on a phone",
     "کاربر روی گوشی اندروید سایت را باز می‌کند و می‌خواهد trojan:// را به عبارت‌های جستجو اضافه "
     "و ss:// را حذف کند. انتظار دارد نتایج فوراً عوض شوند، ورودی اشتباه پذیرفته نشود و تغییراتش "
     "ذخیره بمانند.", "mobile"),
]


# ---------------------------------------------------------------------------
# 5) Browser + runner
# ---------------------------------------------------------------------------
COMMON_BROWSERS = [
    r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files\Google\Chrome\Application\chrome.exe",
    r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
    os.path.expandvars(r"%LOCALAPPDATA%\Google\Chrome\Application\chrome.exe"),
    "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
    "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge",
    "/usr/bin/google-chrome", "/usr/bin/google-chrome-stable",
    "/usr/bin/chromium", "/usr/bin/chromium-browser", "/usr/bin/microsoft-edge",
]


async def launch_browser(p):
    opts = {"headless": HEADLESS, "slow_mo": SLOW_MO}
    for channel in ("msedge", "chrome"):
        try:
            return await p.chromium.launch(channel=channel, **opts), channel
        except Exception:
            pass
    for path in COMMON_BROWSERS:
        if path and os.path.isfile(path):
            try:
                return await p.chromium.launch(executable_path=path, **opts), Path(path).stem
            except Exception:
                pass
    try:
        return await p.chromium.launch(**opts), "chromium"
    except Exception:
        print(f"{CYAN}Downloading a test browser (only the first time)...{RESET}")
        subprocess.run([sys.executable, "-m", "playwright", "install", "chromium"])
        return await p.chromium.launch(**opts), "chromium"


async def run_scenario(browser, html_uri, fn, number, title_fa, title_en, story, device):
    sc = Scenario(number, title_fa, title_en, story, device)
    print(f"\n{BOLD}{CYAN}Scenario {number}: {title_en}{RESET}  {DIM}({device}){RESET}")
    mock = MockNetwork()
    if device == "mobile":
        ctx_opts = {"viewport": {"width": 390, "height": 844}, "device_scale_factor": 2,
                    "is_mobile": True, "has_touch": True}
    else:
        ctx_opts = {"viewport": {"width": 1366, "height": 860}}
    context = await browser.new_context(accept_downloads=True, locale="fa-IR", **ctx_opts)
    started = time.perf_counter()
    try:
        await context.add_init_script(CLIPBOARD_STUB)
        await context.route("**/*", mock.handle)
        page = await context.new_page()
        page.set_default_timeout(15000)
        sc.page = page
        page_errors = []
        page.on("pageerror", lambda e: page_errors.append(str(e)))
        await page.goto(html_uri)
        await page.wait_for_selector("#fetchBtn")
        await fn(page, sc, mock)
        if page_errors and sc.passed:
            sc.passed = False
            sc.steps.append({"title": "بدون خطای جاوااسکریپت", "ok": False,
                             "detail": "خطای جاوااسکریپت در صفحه: " + page_errors[0][:300], "shot": None})
            print(f"   {RED}[FAIL] JavaScript error on the page: {page_errors[0][:200]}{RESET}")
    except Exception as exc:  # noqa: BLE001
        sc.passed = False
        sc.steps.append({"title": "اجرای سناریو", "ok": False, "detail": f"{type(exc).__name__}: {exc}"[:400], "shot": None})
        print(f"   {RED}[ERROR] {type(exc).__name__}: {exc}{RESET}")
    finally:
        sc.seconds = time.perf_counter() - started
        await mock.settle()
        try:
            await context.unroute_all(behavior="ignoreErrors")
        except Exception:
            pass
        try:
            await context.close()
        except Exception:
            pass
    return sc


async def run_all(html_path: Path):
    from playwright.async_api import async_playwright
    REPORT_DIR.mkdir(exist_ok=True)
    for old in REPORT_DIR.glob("e2e_s*_step*.png"):
        try:
            old.unlink()
        except OSError:
            pass
    async with async_playwright() as p:
        browser, browser_name = await launch_browser(p)
        print(f"{DIM}Browser: {browser_name} {browser.version}{RESET}")
        results = []
        try:
            for i, (fn, t_fa, t_en, story, device) in enumerate(SCENARIOS, 1):
                results.append(await run_scenario(browser, html_path.as_uri(), fn, i, t_fa, t_en, story, device))
        finally:
            await browser.close()
    return results, f"{browser_name} {browser.version}"


# ---------------------------------------------------------------------------
# 6) HTML report
# ---------------------------------------------------------------------------
def write_report(results, browser_label, html_path, total_seconds) -> Path:
    esc = html_lib.escape
    fa = lambda n: str(n).translate(str.maketrans("0123456789", "۰۱۲۳۴۵۶۷۸۹"))  # noqa: E731
    passed = sum(1 for r in results if r.passed)
    steps_total = sum(len(r.steps) for r in results)
    steps_ok = sum(1 for r in results for s in r.steps if s["ok"])
    all_ok = passed == len(results)
    cards = []
    for r in results:
        rows = []
        for i, s in enumerate(r.steps, 1):
            icon, cls = ("✓", "ok") if s["ok"] else (("✗", "bad") if s["ok"] is False else ("–", "skip"))
            shot = (f'<a href="{esc(s["shot"])}" target="_blank"><img src="{esc(s["shot"])}" loading="lazy" alt=""></a>'
                    if s["shot"] else "")
            rows.append(f'<tr class="{cls}"><td class="n">{fa(i)}</td><td class="st">{icon}</td>'
                        f'<td><b>{esc(s["title"])}</b><div class="d">{esc(s["detail"])}</div></td>'
                        f'<td class="shot">{shot}</td></tr>')
        device = "موبایل (۳۹۰×۸۴۴)" if r.device == "mobile" else "دسکتاپ (۱۳۶۶×۸۶۰)"
        cards.append(f'''
<section class="card">
  <div class="head">
    <div><span class="num">سناریوی {fa(r.number)}</span><h2>{esc(r.title_fa)}</h2></div>
    <span class="badge {"ok" if r.passed else "bad"}">{"قبول" if r.passed else "رد"}</span>
  </div>
  <p class="story"><b>از دید کاربر:</b> {esc(r.story_fa)}</p>
  <p class="meta">دستگاه: {device} • زمان: {fa(f"{r.seconds:.1f}")} ثانیه • مراحل: {fa(sum(1 for s in r.steps if s["ok"]))} از {fa(len(r.steps))}</p>
  <table>{"".join(rows)}</table>
</section>''')
    now = datetime.now().strftime("%Y-%m-%d %H:%M")
    page = f'''<!DOCTYPE html>
<html lang="fa" dir="rtl"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>گزارش تست E2E — جمع‌کنندهٔ کانفیگ</title>
<style>
body {{ font-family: Vazirmatn, Tahoma, "Segoe UI", sans-serif; background:#f4f6f8; color:#15202b; margin:0; line-height:1.8; }}
.wrap {{ max-width: 1000px; margin: 0 auto; padding: 28px 18px 60px; }}
h1 {{ margin:0; font-size:24px; }}
.sub {{ color:#64717d; margin:4px 0 20px; font-size:14px; }}
.summary {{ display:grid; grid-template-columns: repeat(auto-fit, minmax(180px,1fr)); gap:12px; margin-bottom:22px; }}
.box {{ background:#fff; border:1px solid #e3e8ec; border-radius:14px; padding:14px 16px; }}
.box .v {{ font-size:26px; font-weight:800; }} .box .l {{ color:#64717d; font-size:13px; }}
.box.big {{ background:{"#e7f6ec" if all_ok else "#fdf0e9"}; border-color:{"#15803d" if all_ok else "#c2410c"}; }}
.box.big .v {{ color:{"#15803d" if all_ok else "#c2410c"}; }}
.card {{ background:#fff; border:1px solid #e3e8ec; border-radius:14px; padding:18px; margin-bottom:18px; }}
.head {{ display:flex; justify-content:space-between; align-items:flex-start; gap:10px; }}
.head h2 {{ margin:0; font-size:18px; }} .num {{ color:#0f766e; font-size:13px; font-weight:700; }}
.badge {{ padding:4px 14px; border-radius:99px; font-weight:700; font-size:14px; white-space:nowrap; }}
.badge.ok {{ background:#e7f6ec; color:#15803d; }} .badge.bad {{ background:#fdf0e9; color:#c2410c; }}
.story {{ background:#f8fafb; border-radius:10px; padding:10px 14px; font-size:14px; margin:12px 0 6px; }}
.meta {{ color:#64717d; font-size:13px; margin:0 0 10px; }}
table {{ width:100%; border-collapse:collapse; }}
td {{ border-top:1px solid #eef1f4; padding:10px 6px; vertical-align:top; font-size:14px; }}
td.n {{ width:26px; color:#64717d; }} td.st {{ width:26px; font-weight:800; font-size:17px; }}
tr.ok td.st {{ color:#15803d; }} tr.bad td.st {{ color:#c2410c; }} tr.skip td {{ color:#9aa5ae; }}
tr.bad .d {{ color:#c2410c; }}
.d {{ color:#64717d; font-size:13px; }}
td.shot {{ width:170px; }} td.shot img {{ width:160px; border:1px solid #e3e8ec; border-radius:8px; display:block; }}
.note {{ color:#64717d; font-size:13px; background:#fff; border:1px dashed #cfd6dc; border-radius:12px; padding:12px 16px; }}
@media (max-width:640px) {{ td.shot {{ display:none; }} }}
</style></head><body><div class="wrap">
<h1>گزارش تست End-to-End — جمع‌کنندهٔ کانفیگ</h1>
<p class="sub">تاریخ اجرا: {fa(now)} • مرورگر: {esc(browser_label)} • فایل تست‌شده: {esc(html_path.name)}</p>
<div class="summary">
  <div class="box big"><div class="v">{"همه قبول ✓" if all_ok else "رد شد ✗"}</div><div class="l">نتیجهٔ کلی</div></div>
  <div class="box"><div class="v">{fa(passed)} / {fa(len(results))}</div><div class="l">سناریوهای قبول‌شده</div></div>
  <div class="box"><div class="v">{fa(steps_ok)} / {fa(steps_total)}</div><div class="l">مراحل قبول‌شده</div></div>
  <div class="box"><div class="v">{fa(f"{total_seconds:.0f}")} ثانیه</div><div class="l">زمان کل</div></div>
</div>
{"".join(cards)}
<p class="note">روش تست: هر سناریو در یک پنجرهٔ تازهٔ مرورگر (بدون دادهٔ قبلی) و با ابزار Playwright اجرا شد؛
کلیک، تایپ و انتخاب‌ها دقیقاً مثل کاربر واقعی انجام شدند. برای اینکه نتیجه همیشه تکرارپذیر باشد، صفحه‌های تلگرام و
سرورهای کانفیگ شبیه‌سازی شدند (Network Mocking): سرور سریع (~۱۲۰ms)، سرور کند (~۶۰۰ms)، سرور خاموش و کانال خصوصی.
کلیپ‌بورد واقعی سیستم هم دست نخورد. روی هر تصویر کلیک کنید تا بزرگ شود.</p>
</div></body></html>'''
    out = REPORT_DIR / "e2e_report.html"
    out.write_text(page, encoding="utf-8")
    return out


# ---------------------------------------------------------------------------
def main():
    print(f"{BOLD}Config Collector - End-to-End Tests{RESET}")
    print(DIM + "=" * 44 + RESET)
    html_path = find_html()
    print(f"{DIM}Testing: {html_path}{RESET}")
    ensure_playwright()
    if os.name == "nt" and sys.version_info < (3, 8):
        print(f"{RED}Python 3.8 or newer is required.{RESET}")
        pause_before_exit(1)

    started = time.perf_counter()
    try:
        results, browser_label = asyncio.run(run_all(html_path))
    except Exception:
        traceback.print_exc()
        print(f"\n{RED}The test run could not start (see the error above).{RESET}")
        pause_before_exit(1)
    total = time.perf_counter() - started

    report = write_report(results, browser_label, html_path, total)
    passed = sum(1 for r in results if r.passed)
    print("\n" + DIM + "=" * 44 + RESET)
    for r in results:
        mark = f"{GREEN}PASS{RESET}" if r.passed else f"{RED}FAIL{RESET}"
        ok_steps = sum(1 for s in r.steps if s["ok"])
        print(f" [{mark}] Scenario {r.number}: {r.title_en}  ({ok_steps}/{len(r.steps)} steps, {r.seconds:.1f}s)")
    color = GREEN if passed == len(results) else RED
    print(f"\n{BOLD}{color}{passed}/{len(results)} scenarios passed{RESET}  in {total:.1f}s")
    print(f"Report: {report}")
    if "--no-open" not in ARGS:
        try:
            webbrowser.open(report.as_uri())
        except Exception:
            pass
    pause_before_exit(0 if passed == len(results) else 1)


if __name__ == "__main__":
    main()
