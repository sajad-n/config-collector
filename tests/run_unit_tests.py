# -*- coding: utf-8 -*-
"""
Unit Test برای «جمع‌کنندهٔ کانفیگ» (config-collector.html)
============================================================

هر تابع منطقی صفحه (خواندن نام کانال، جدا کردن لینک‌ها، خواندن vmess/ss، ساختن آدرس
پروکسی، فیلتر و مرتب‌سازی، ...) جداگانه و بدون اینترنت تست می‌شود.

چون منطق برنامه به زبان JavaScript داخل فایل html است، توابع داخل موتور واقعی مرورگر
(Chromium/Edge) و با چارچوب استاندارد unittest پایتون صدا زده می‌شوند. همهٔ درخواست‌های
شبکه در این تست مسدود است؛ یعنی هیچ تستی به اینترنت وابسته نیست.

اجرا: روی فایل دوبار کلیک کنید (یا: python run_unit_tests.py)
گزینه‌ها: --no-open (گزارش باز نشود)  --no-pause (در آخر منتظر Enter نماند)
"""

import base64
import html as html_lib
import json
import os
import subprocess
import sys
import time
import unittest
import webbrowser
from datetime import datetime
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass
if os.name == "nt":
    os.system("")

GREEN, RED, CYAN, DIM, BOLD, RESET = "\033[92m", "\033[91m", "\033[96m", "\033[2m", "\033[1m", "\033[0m"
SCRIPT_DIR = Path(__file__).resolve().parent
REPORT_DIR = SCRIPT_DIR / "reports"
ARGS = sys.argv[1:]


def pause_before_exit(code):
    if sys.stdin and sys.stdin.isatty() and "--no-pause" not in ARGS:
        try:
            input("\nPress Enter to close...")
        except EOFError:
            pass
    sys.exit(code)


def ensure_playwright():
    try:
        import playwright  # noqa: F401
        return
    except ImportError:
        pass
    print(f"{CYAN}Installing Playwright (only the first time)...{RESET}")
    cmd = [sys.executable, "-m", "pip", "install", "--disable-pip-version-check", "playwright"]
    if subprocess.run(cmd).returncode != 0 and subprocess.run(cmd + ["--user"]).returncode != 0:
        print(f"{RED}Could not install Playwright. Check your internet/VPN and run again.{RESET}")
        pause_before_exit(1)
    import importlib
    importlib.invalidate_caches()


def find_html():
    if "--html" in ARGS and ARGS.index("--html") + 1 < len(ARGS):
        p = Path(ARGS[ARGS.index("--html") + 1]).expanduser().resolve()
        if p.is_file():
            return p
    for folder in (SCRIPT_DIR, SCRIPT_DIR.parent):
        p = folder / "config-collector.html"
        if p.is_file():
            return p
    for folder in (SCRIPT_DIR, SCRIPT_DIR.parent):
        for p in sorted(folder.glob("*.html")):
            try:
                if 'id="fetchBtn"' in p.read_text(encoding="utf-8", errors="ignore"):
                    return p
            except OSError:
                pass
    print(f"{RED}config-collector.html was not found (looked in {SCRIPT_DIR} and its parent).{RESET}")
    pause_before_exit(1)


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


def launch_browser(p):
    for channel in ("msedge", "chrome"):
        try:
            return p.chromium.launch(channel=channel, headless=True), channel
        except Exception:
            pass
    for path in COMMON_BROWSERS:
        if path and os.path.isfile(path):
            try:
                return p.chromium.launch(executable_path=path, headless=True), Path(path).stem
            except Exception:
                pass
    try:
        return p.chromium.launch(headless=True), "chromium"
    except Exception:
        print(f"{CYAN}Downloading a test browser (only the first time)...{RESET}")
        subprocess.run([sys.executable, "-m", "playwright", "install", "chromium"])
        return p.chromium.launch(headless=True), "chromium"


# ---------------------------------------------------------------------------
# Shared page (opened once, state reset before every test)
# ---------------------------------------------------------------------------
class Env:
    pw = None
    browser = None
    browser_label = ""
    page = None
    html = None


RESET_STATE = """() => {
  state.channels = [];
  state.settings = { limit: 20, timeout: 3000, autoTest: false, proxy: "", protocols: [...DEFAULT_PROTOCOLS] };
  state.result = null; state.filter = "all"; state.query = ""; state.sort = "new";
  state.okOnly = false; state.busy = false;
  rawMessages = [];
  proxyOrder = PUBLIC_PROXIES.map((p) => p.id);
  try { localStorage.clear(); } catch (e) {}
  return true;
}"""


def js(expression, arg=None):
    """یک عبارت/تابع JavaScript را در صفحه اجرا می‌کند و نتیجه را برمی‌گرداند."""
    return Env.page.evaluate(expression, arg)


class PageTestCase(unittest.TestCase):
    def setUp(self):
        js(RESET_STATE)


def b64(obj):
    return base64.b64encode(json.dumps(obj).encode()).decode()


# ---------------------------------------------------------------------------
# 1) نام کانال
# ---------------------------------------------------------------------------
class T01_ChannelName(PageTestCase):
    """خواندن نام کانال از ورودی کاربر (normalizeChannel)"""

    def test_accepts_all_common_formats(self):
        """فرمت‌های @name ،t.me/name ،https://t.me/s/name/ و telegram.me/name همه به name تبدیل می‌شوند"""
        cases = ["@v2ray_conf", "v2ray_conf", "t.me/v2ray_conf", "https://t.me/v2ray_conf",
                 "https://t.me/s/v2ray_conf/", "http://telegram.me/v2ray_conf", "  @v2ray_conf  "]
        got = js("(list) => list.map(normalizeChannel)", cases)
        self.assertEqual(got, ["v2ray_conf"] * len(cases))

    def test_keeps_original_letter_case(self):
        """بزرگی و کوچکی حروف نام کانال حفظ می‌شود"""
        self.assertEqual(js("normalizeChannel('@MyChannel_1')"), "MyChannel_1")

    def test_rejects_invalid_names(self):
        """نام کوتاه، شروع با عدد، فاصله‌دار، سایت دیگر و ورودی خالی رد می‌شوند"""
        bad = ["ab", "1channel", "bad name", "https://example.com/x", "", "@", "a" * 40, "t.me/+invitecode"]
        got = js("(list) => list.map(normalizeChannel)", bad)
        self.assertEqual(got, [None] * len(bad))


# ---------------------------------------------------------------------------
# 2) عبارت‌های جستجو
# ---------------------------------------------------------------------------
class T02_SearchPrefix(PageTestCase):
    """خواندن عبارت جستجو از ورودی کاربر (normalizeProto)"""

    def test_normalizes_prefix(self):
        """vmess:// ،VMESS ،trojan: و hy2 به شکل استاندارد (حروف کوچک، بدون ://) درمی‌آیند"""
        got = js("(l) => l.map(normalizeProto)", ["vmess://", "VMESS", "trojan:", "hy2", " tuic:// ", "ss://abc"])
        self.assertEqual(got, ["vmess", "vmess", "trojan", "hy2", "tuic", "ss"])

    def test_rejects_invalid_prefix(self):
        """عدد خالی، فاصله، علامت‌های غیرمجاز و ورودی خالی رد می‌شوند"""
        got = js("(l) => l.map(normalizeProto)", ["123", "bad name", "vl$ess", "", "://", "a" * 30])
        self.assertEqual(got, [None] * 6)

    def test_default_prefixes(self):
        """عبارت‌های پیش‌فرض: vless ،vmess ،ss و hysteria2"""
        self.assertEqual(js("DEFAULT_PROTOCOLS"), ["vless", "vmess", "ss", "hysteria2"])


# ---------------------------------------------------------------------------
# 3) جدا کردن لینک‌ها از متن پیام
# ---------------------------------------------------------------------------
VLESS = "vless://uuid-1@de.example.com:443?security=reality&sni=a.com&type=tcp#%F0%9F%87%A9%F0%9F%87%AA%20Germany"
VMESS = "vmess://" + b64({"v": "2", "ps": "France", "add": "fr.example.com", "port": "8443", "tls": "tls"})
SS = "ss://Y2hhY2hhMjAtaWV0Zi1wb2x5MTMwNTpwYXNz@nl.example.com:8388#NL"
HY2 = "hysteria2://pw@fi.example.com:443?sni=fi.example.com#FI"
TROJAN = "trojan://pw@tr.example.com:443#TR"


class T03_ExtractLinks(PageTestCase):
    """جدا کردن لینک‌های کانفیگ از متن پیام (extractLinks)"""

    def extract(self, text):
        return js("(t) => extractLinks(t)", text)

    def test_extracts_every_default_protocol(self):
        """از یک پیام با چهار نوع لینک، هر چهار لینک با نوع درست جدا می‌شوند"""
        found = self.extract(f"سلام\n{VLESS}\n{VMESS}\n{SS}\n{HY2}")
        self.assertEqual([f["protocol"] for f in found], ["vless", "vmess", "ss", "hysteria2"])
        self.assertEqual([f["link"] for f in found], [VLESS, VMESS, SS, HY2])

    def test_vmess_is_never_counted_as_ss(self):
        """لینک vmess:// (که آخرش ss:// دارد) به‌اشتباه ss شناخته نمی‌شود"""
        found = self.extract("کانفیگ: " + VMESS)
        self.assertEqual([f["protocol"] for f in found], ["vmess"])
        js("() => { state.settings.protocols = ['ss']; }")
        self.assertEqual(self.extract("کانفیگ: " + VMESS), [])

    def test_ignores_prefixes_not_in_list(self):
        """trojan:// تا وقتی به عبارت‌ها اضافه نشده جدا نمی‌شود"""
        self.assertEqual(self.extract(TROJAN), [])

    def test_custom_prefix_is_extracted(self):
        """بعد از افزودن trojan به عبارت‌ها، لینک trojan جدا می‌شود"""
        js("() => { state.settings.protocols.push('trojan'); }")
        found = self.extract("x " + TROJAN + " y")
        self.assertEqual([(f["protocol"], f["link"]) for f in found], [("trojan", TROJAN)])

    def test_trailing_punctuation_and_text_are_not_part_of_link(self):
        """نقطه، ویرگول، پرانتز و «،» آخر لینک و متن خط بعد جزو لینک حساب نمی‌شوند"""
        text = f"({SS}).\n{HY2}،\n{VLESS}\nکانفیگ جدید"
        links = [f["link"] for f in self.extract(text)]
        self.assertEqual(links, [SS, HY2, VLESS])

    def test_uppercase_scheme_is_normalized(self):
        """VLESS:// با حروف بزرگ هم پیدا و به vless:// تبدیل می‌شود"""
        found = self.extract(VLESS.replace("vless://", "VLESS://"))
        self.assertEqual(found[0]["protocol"], "vless")
        self.assertTrue(found[0]["link"].startswith("vless://"))

    def test_too_short_links_are_ignored(self):
        """لینک‌های ناقص و خیلی کوتاه (مثل ss://abc) نادیده گرفته می‌شوند"""
        self.assertEqual(self.extract("ss://abc vless://x"), [])

    def test_name_is_url_decoded(self):
        """نام کانفیگ (بعد از #) از حالت کدشده خارج می‌شود؛ ایموجی پرچم هم درست خوانده می‌شود"""
        self.assertEqual(self.extract(VLESS)[0]["name"], "🇩🇪 Germany")

    def test_empty_text(self):
        """متن خالی یا بدون لینک خطا نمی‌دهد و نتیجه خالی است"""
        self.assertEqual(js("[extractLinks(''), extractLinks(null), extractLinks('سلام')]"), [[], [], []])


# ---------------------------------------------------------------------------
# 4) خواندن مشخصات هر نوع لینک
# ---------------------------------------------------------------------------
class T04_ParseLink(PageTestCase):
    """خواندن سرور، پورت، نام و TLS از هر نوع لینک (parseLink)"""

    def parse(self, proto, link):
        return js("([p, l]) => parseLink(p, l)", [proto, link])

    def test_vless_reality(self):
        """vless با security=reality: سرور، پورت و TLS=بله"""
        r = self.parse("vless", VLESS)
        self.assertEqual((r["host"], r["port"], r["tls"]), ("de.example.com", 443, True))

    def test_vless_without_tls(self):
        """vless با security=none: TLS=خیر"""
        r = self.parse("vless", "vless://u@1.2.3.4:8080?security=none&type=tcp#X")
        self.assertEqual((r["host"], r["port"], r["tls"], r["name"]), ("1.2.3.4", 8080, False, "X"))

    def test_vmess_base64_json(self):
        """vmess (JSON کدشده با base64): نام، سرور، پورت و TLS از داخل JSON خوانده می‌شوند"""
        r = self.parse("vmess", VMESS)
        self.assertEqual((r["name"], r["host"], r["port"], r["tls"]), ("France", "fr.example.com", 8443, True))

    def test_vmess_with_persian_name_and_urlsafe_base64(self):
        """vmess با نام فارسی و base64 بدون = آخر هم درست خوانده می‌شود"""
        raw = base64.urlsafe_b64encode(json.dumps({"ps": "سرور آلمان", "add": "a.b.c", "port": 443}).encode()).decode().rstrip("=")
        r = self.parse("vmess", "vmess://" + raw)
        self.assertEqual((r["name"], r["host"], r["port"]), ("سرور آلمان", "a.b.c", 443))

    def test_ss_sip002(self):
        """ss با فرمت جدید (method:pass@host:port)"""
        r = self.parse("ss", SS)
        self.assertEqual((r["host"], r["port"], r["name"]), ("nl.example.com", 8388, "NL"))

    def test_ss_legacy_full_base64(self):
        """ss با فرمت قدیمی که کل آن base64 است"""
        raw = base64.b64encode(b"aes-256-gcm:pass@9.8.7.6:1234").decode()
        r = self.parse("ss", f"ss://{raw}#Old")
        self.assertEqual((r["host"], r["port"], r["name"]), ("9.8.7.6", 1234, "Old"))

    def test_ipv6_server(self):
        """سرور IPv6 داخل [] درست خوانده می‌شود"""
        r = self.parse("vless", "vless://u@[2001:db8::1]:443?security=tls#V6")
        self.assertEqual((r["host"], r["port"]), ("2001:db8::1", 443))

    def test_trojan_tls_default(self):
        """trojan به‌طور پیش‌فرض TLS دارد، مگر security=none باشد"""
        self.assertTrue(self.parse("trojan", TROJAN)["tls"])
        self.assertFalse(self.parse("trojan", "trojan://p@h.com:80?security=none#x")["tls"])

    def test_broken_link_does_not_crash(self):
        """لینک خراب خطا نمی‌دهد؛ فقط سرور خالی برمی‌گرداند"""
        r = self.parse("vmess", "vmess://!!!not-base64!!!")
        self.assertEqual((r["host"], r["port"]), ("", 0))


# ---------------------------------------------------------------------------
# 5) خواندن صفحهٔ تلگرام
# ---------------------------------------------------------------------------
TG_PAGE = """<html><body><div class="tgme_channel_info">x</div>
<div class="tgme_widget_message" data-post="chan/41"><div class="tgme_widget_message_text">خط اول<br/>
<code>vless://u@h.com:443#A</code>متن بعد</div>
<a class="tgme_widget_message_date" href="#"><time datetime="2026-12-01T10:00:00+00:00">x</time></a></div>
<div class="tgme_widget_message" data-post="chan/42"><div class="tgme_widget_message_text">سلام</div></div>
</body></html>"""


class T05_TelegramPage(PageTestCase):
    """خواندن پیام‌ها از HTML صفحهٔ عمومی کانال (parsePage)"""

    def test_reads_messages_ids_dates_and_text(self):
        """شمارهٔ پیام، تاریخ و متن خوانده می‌شود؛ <br> به خط جدید تبدیل می‌شود"""
        r = js("(h) => parsePage(h)", TG_PAGE)
        self.assertTrue(r["isChannel"])
        self.assertEqual([m["id"] for m in r["messages"]], [41, 42])
        self.assertEqual(r["messages"][0]["date"], "2026-12-01T10:00:00+00:00")
        self.assertIn("خط اول\n", r["messages"][0]["text"])
        self.assertIsNone(r["messages"][1]["date"])

    def test_code_block_is_separated_from_text(self):
        """متنی که بلافاصله بعد از <code> آمده به لینک نمی‌چسبد"""
        links = js("(h) => extractLinks(parsePage(h).messages[0].text).map(x => x.link)", TG_PAGE)
        self.assertEqual(links, ["vless://u@h.com:443#A"])

    def test_private_or_missing_channel(self):
        """صفحهٔ کانال خصوصی/ناموجود: بدون پیام و isChannel=خیر"""
        r = js("(h) => parsePage(h)", '<html><div class="tgme_page">x</div></html>')
        self.assertEqual((r["messages"], r["isChannel"]), ([], False))


# ---------------------------------------------------------------------------
# 6) آدرس پروکسی شخصی
# ---------------------------------------------------------------------------
class T06_ProxyUrl(PageTestCase):
    """ساختن آدرس درخواست برای پروکسی شخصی (proxyCandidates)"""

    def build(self, own):
        return js("""(own) => { state.settings.proxy = own;
            const c = proxyCandidates(); return [c.length, c[0].url('https://t.me/s/abcd?before=5')]; }""", own)

    def test_cloudflare_root_address(self):
        """آدرس Cloudflare (بدون مسیر) ← /?url="""
        n, url = self.build("https://x.workers.dev/")
        self.assertEqual(url, "https://x.workers.dev/?url=https%3A%2F%2Ft.me%2Fs%2Fabcd%3Fbefore%3D5")
        self.assertEqual(n, js("PUBLIC_PROXIES.length") + 1)

    def test_vercel_path_address(self):
        """آدرس Vercel با مسیر /api/tg ← ?url="""
        _, url = self.build("https://x.vercel.app/api/tg")
        self.assertTrue(url.startswith("https://x.vercel.app/api/tg?url=https%3A%2F%2Ft.me"))

    def test_template_and_existing_query(self):
        """الگوی {url} و آدرسی که خودش ? دارد"""
        self.assertEqual(self.build("https://p.io/get?u={url}")[1],
                         "https://p.io/get?u=https%3A%2F%2Ft.me%2Fs%2Fabcd%3Fbefore%3D5")
        self.assertTrue(self.build("https://p.io/f?key=1")[1].startswith("https://p.io/f?key=1&url="))

    def test_without_own_proxy_only_public_services(self):
        """بدون پروکسی شخصی فقط سرویس‌های عمومی استفاده می‌شوند"""
        self.assertEqual(js("proxyCandidates().length"), js("PUBLIC_PROXIES.length"))


# ---------------------------------------------------------------------------
# 7) تست کانفیگ (حالت‌هایی که به شبکه نیاز ندارند)
# ---------------------------------------------------------------------------
class T07_Probe(PageTestCase):
    """قوانین تست کانفیگ (probe) بدون اتصال به شبکه"""

    def probe(self, item):
        return js("async (it) => await probe(it, 1000)", item)

    def test_udp_protocols_are_not_testable(self):
        """hysteria2 ،tuic و hy2 روی UDP هستند ← «تست ممکن نیست»"""
        for proto in ("hysteria2", "tuic", "hy2"):
            self.assertEqual(self.probe({"protocol": proto, "host": "a.com", "port": 443}), {"s": "na", "why": "UDP"})

    def test_browser_blocked_port(self):
        """پورتی که مرورگر اجازه نمی‌دهد (مثل 6667) ← «قابل تست نیست»"""
        r = self.probe({"protocol": "vless", "host": "a.com", "port": 6667, "tls": False})
        self.assertEqual(r["s"], "na")

    def test_missing_address(self):
        """لینکی که سرور/پورت ندارد ← «قابل تست نیست»"""
        self.assertEqual(self.probe({"protocol": "vless", "host": "", "port": 0})["s"], "na")


# ---------------------------------------------------------------------------
# 8) فیلتر، جستجو و مرتب‌سازی
# ---------------------------------------------------------------------------
ITEMS = [
    {"key": 0, "protocol": "vless", "link": "vless://a", "name": "Germany", "server": "a:1", "channel": "c1", "test": {"s": "ok", "ms": 300}},
    {"key": 1, "protocol": "vless", "link": "vless://b", "name": "Dead", "server": "b:1", "channel": "c1", "test": {"s": "dead"}},
    {"key": 2, "protocol": "ss", "link": "ss://c", "name": "NL", "server": "c:1", "channel": "c2", "test": {"s": "unknown"}},
    {"key": 3, "protocol": "vmess", "link": "vmess://d", "name": "France", "server": "d:1", "channel": "c2", "test": {"s": "ok", "ms": 90}},
    {"key": 4, "protocol": "trojan", "link": "trojan://e", "name": "TR", "server": "e:1", "channel": "c2", "test": {"s": "ok", "ms": 10}},
]


class T08_FilterSort(PageTestCase):
    """فیلتر نوع، «فقط سالم‌ها»، جستجو و مرتب‌سازی با پینگ (visibleItems)"""

    def visible(self, **opts):
        return js("""([items, o]) => {
            state.result = { items, channels: [], duplicates: 0 };
            Object.assign(state, o);
            return visibleItems().map(i => i.name); }""", [ITEMS, opts])

    def test_hidden_prefix_items_are_excluded(self):
        """کانفیگ‌هایی که عبارتشان در لیست نیست (trojan) نمایش داده نمی‌شوند"""
        self.assertEqual(self.visible(), ["Germany", "Dead", "NL", "France"])

    def test_filter_by_protocol(self):
        """فیلتر روی vless فقط vless ها را نشان می‌دهد"""
        self.assertEqual(self.visible(filter="vless"), ["Germany", "Dead"])

    def test_ok_only_sorted_by_ping(self):
        """«فقط سالم‌ها» + «کمترین پینگ» ← سالم‌ها به ترتیب پینگ"""
        self.assertEqual(self.visible(okOnly=True, sort="ping"), ["France", "Germany"])

    def test_sort_puts_untested_and_dead_last(self):
        """در مرتب‌سازی با پینگ: سالم‌ها، بعد نامعلوم، و خاموش‌ها آخر"""
        self.assertEqual(self.visible(sort="ping"), ["France", "Germany", "NL", "Dead"])

    def test_search_is_case_insensitive(self):
        """جستجو در نام، سرور و کانال، بدون حساسیت به حروف بزرگ و کوچک"""
        self.assertEqual(self.visible(query="FRANCE"), ["France"])
        self.assertEqual(self.visible(query="c2"), ["NL", "France"])


# ---------------------------------------------------------------------------
# 9) جستجوی دوباره بعد از تغییر عبارت‌ها
# ---------------------------------------------------------------------------
class T09_Reextract(PageTestCase):
    """اعمال فوری عبارت‌های جدید روی پیام‌های دریافت‌شده (reextract)"""

    def test_new_prefix_applies_without_refetch_and_keeps_test_results(self):
        """با افزودن trojan، لینک trojan بدون دریافت دوباره پیدا می‌شود و نتیجهٔ تست بقیه حفظ می‌شود"""
        r = js("""([vless, trojan]) => {
            rawMessages = [{ channel: 'c1', id: 1, date: '2026-12-01T10:00:00Z', text: vless + '\\n' + trojan }];
            state.result = { items: [{ key: 0, protocol: 'vless', link: vless, channel: 'c1', test: { s: 'ok', ms: 50 } }],
                             channels: [{ channel: 'c1', ok: true, count: 1, messages: 1 }], duplicates: 0 };
            state.settings.protocols.push('trojan');
            const done = reextract();
            return { done, protos: state.result.items.map(i => i.protocol),
                     test: state.result.items.find(i => i.protocol === 'vless').test,
                     count: state.result.channels[0].count };
        }""", [VLESS, TROJAN])
        self.assertTrue(r["done"])
        self.assertEqual(sorted(r["protos"]), ["trojan", "vless"])
        self.assertEqual(r["test"], {"s": "ok", "ms": 50})
        self.assertEqual(r["count"], 2)

    def test_without_messages_in_memory(self):
        """اگر پیامی در حافظه نیست (مثلاً بعد از بستن صفحه)، false برمی‌گرداند و چیزی خراب نمی‌شود"""
        self.assertFalse(js("reextract()"))


# ---------------------------------------------------------------------------
# 10) ابزارهای کمکی
# ---------------------------------------------------------------------------
class T10_Helpers(PageTestCase):
    """ابزارهای کمکی: اعداد فارسی، زمان نسبی، رنگ‌ها و base64"""

    def test_persian_digits(self):
        """اعداد با رقم فارسی نمایش داده می‌شوند"""
        self.assertEqual(js("fmt(1234567)"), "۱٬۲۳۴٬۵۶۷")
        self.assertEqual(js("fmt(0)"), "۰")

    def test_time_ago(self):
        """زمان نسبی: «همین الان»، «۲ ساعت پیش» و تاریخ نامعتبر بدون خطا"""
        self.assertEqual(js("timeAgo(new Date().toISOString())"), "همین الان")
        two_hours = js("timeAgo(new Date(Date.now() - 2*3600*1000).toISOString())")
        self.assertIn("۲", two_hours)
        self.assertIn("ساعت", two_hours)
        self.assertEqual(js("[timeAgo(''), timeAgo(null), timeAgo('not-a-date')]"), ["", "", ""])

    def test_protocol_colors_are_stable(self):
        """رنگ هر عبارت ثابت است؛ عبارت‌های ناشناخته هم همیشه یک رنگ می‌گیرند"""
        self.assertEqual(js("protoColor('vless')"), "#2563eb")
        self.assertEqual(js("protoColor('abc') === protoColor('abc')"), True)
        self.assertRegex(js("protoColor('something-new')"), r"^#[0-9a-f]{6}$")

    def test_base64_decode(self):
        """base64 معمولی، url-safe و بدون = درست خوانده می‌شود؛ فارسی هم سالم می‌ماند"""
        raw = base64.urlsafe_b64encode("سلام?>".encode()).decode().rstrip("=")
        self.assertEqual(js("(s) => b64decode(s)", raw), "سلام?>")
        self.assertEqual(js("b64decode('!!!')"), "")

    def test_html_escaping(self):
        """متن خطرناک (کد HTML داخل نام کانفیگ) خنثی می‌شود"""
        self.assertEqual(js("esc('<img src=x onerror=alert(1)>')"), "&lt;img src=x onerror=alert(1)&gt;")


# ---------------------------------------------------------------------------
# 11) رفتار در قطعی اینترنت
# ---------------------------------------------------------------------------
class T11_Offline(PageTestCase):
    """رفتار دریافت وقتی هیچ سرویسی جواب نمی‌دهد (شبکه در این تست کاملاً بسته است)"""

    def test_keeps_previous_results_when_everything_fails(self):
        """اگر همهٔ کانال‌ها خطا بدهند، نتایج قبلی پاک نمی‌شوند و خطا کنار کانال نوشته می‌شود"""
        r = js("""async () => {
            state.channels = ['abcd_chan'];
            state.result = { items: [{ key: 0, protocol: 'vless', link: 'vless://keep', channel: 'abcd_chan' }],
                             channels: [], duplicates: 0, fetchedAt: new Date().toISOString(), seconds: 1 };
            await runFetch();
            return { links: state.result.items.map(i => i.link), report: state.result.channels };
        }""")
        self.assertEqual(r["links"], ["vless://keep"])
        self.assertEqual(len(r["report"]), 1)
        self.assertFalse(r["report"][0]["ok"])
        self.assertIn("هیچ سرویسی جواب نداد", r["report"][0]["error"])

    def test_first_fetch_failure_shows_empty_result(self):
        """اگر بار اول هم خطا بدهد، نتیجه خالی است و برنامه قفل نمی‌شود"""
        r = js("""async () => { state.channels = ['abcd_chan']; await runFetch();
                 return [state.result.items.length, state.busy, document.querySelector('#fetchBtn').disabled]; }""")
        self.assertEqual(r, [0, False, False])


# ---------------------------------------------------------------------------
# Runner + report
# ---------------------------------------------------------------------------
class RecordingResult(unittest.TextTestResult):
    def __init__(self, *a, **kw):
        super().__init__(*a, **kw)
        self.records = []

    def _add(self, test, status, err=None):
        group_doc = (type(test).__doc__ or type(test).__name__).strip()
        doc = (test._testMethodDoc or test._testMethodName).strip()
        msg = ""
        if err:
            text = str(err[1]).strip() or err[0].__name__
            msg = f"{err[0].__name__}: {text.splitlines()[0]}"[:300]
        self.records.append((type(test).__name__, group_doc, doc, status, msg))
        name = f"{type(test).__name__[4:]}.{test._testMethodName}"
        if status == "ok":
            self.stream.writeln(f"  {GREEN}[PASS]{RESET} {name}")
        else:
            self.stream.writeln(f"  {RED}[{status.upper()}]{RESET} {name}\n         {RED}{msg}{RESET}")
        self.stream.flush()

    def addSuccess(self, test):
        unittest.TestResult.addSuccess(self, test)
        self._add(test, "ok")

    def addFailure(self, test, err):
        unittest.TestResult.addFailure(self, test, err)
        self._add(test, "fail", err)

    def addError(self, test, err):
        unittest.TestResult.addError(self, test, err)
        self._add(test, "error", err)


def write_report(records, seconds):
    esc = html_lib.escape
    fa = lambda x: str(x).translate(str.maketrans("0123456789", "۰۱۲۳۴۵۶۷۸۹"))  # noqa: E731
    ok = sum(1 for r in records if r[3] == "ok")
    all_ok = ok == len(records)
    groups, order = {}, []
    for cls, gdoc, doc, status, msg in records:
        if cls not in groups:
            groups[cls] = (gdoc, [])
            order.append(cls)
        groups[cls][1].append((doc, status, msg))
    sections = []
    for i, cls in enumerate(order, 1):
        gdoc, rows = groups[cls]
        g_ok = all(s == "ok" for _, s, _ in rows)
        trs = "".join(
            f'<tr class="{"ok" if s == "ok" else "bad"}"><td class="st">{"✓" if s == "ok" else "✗"}</td>'
            f'<td>{esc(d)}{f"<div class=m>{esc(m)}</div>" if m else ""}</td></tr>' for d, s, m in rows)
        sections.append(f'<section class="card"><div class="head"><h2>{fa(i)}. {esc(gdoc)}</h2>'
                        f'<span class="badge {"ok" if g_ok else "bad"}">{fa(sum(1 for _, s, _ in rows if s == "ok"))}/{fa(len(rows))}</span></div>'
                        f'<table>{trs}</table></section>')
    page = f'''<!DOCTYPE html><html lang="fa" dir="rtl"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1"><title>گزارش Unit Test — جمع‌کنندهٔ کانفیگ</title>
<style>
body {{ font-family: Vazirmatn, Tahoma, "Segoe UI", sans-serif; background:#f4f6f8; color:#15202b; margin:0; line-height:1.8; }}
.wrap {{ max-width: 900px; margin:0 auto; padding:28px 18px 60px; }} h1 {{ margin:0; font-size:24px; }}
.sub {{ color:#64717d; margin:4px 0 20px; font-size:14px; }}
.summary {{ display:grid; grid-template-columns:repeat(auto-fit,minmax(180px,1fr)); gap:12px; margin-bottom:22px; }}
.box {{ background:#fff; border:1px solid #e3e8ec; border-radius:14px; padding:14px 16px; }}
.box .v {{ font-size:26px; font-weight:800; }} .box .l {{ color:#64717d; font-size:13px; }}
.box.big {{ background:{"#e7f6ec" if all_ok else "#fdf0e9"}; border-color:{"#15803d" if all_ok else "#c2410c"}; }}
.box.big .v {{ color:{"#15803d" if all_ok else "#c2410c"}; }}
.card {{ background:#fff; border:1px solid #e3e8ec; border-radius:14px; padding:16px 18px; margin-bottom:14px; }}
.head {{ display:flex; justify-content:space-between; align-items:center; }} .head h2 {{ margin:0; font-size:16px; }}
.badge {{ padding:2px 12px; border-radius:99px; font-weight:700; font-size:13px; }}
.badge.ok {{ background:#e7f6ec; color:#15803d; }} .badge.bad {{ background:#fdf0e9; color:#c2410c; }}
table {{ width:100%; border-collapse:collapse; margin-top:8px; }}
td {{ border-top:1px solid #eef1f4; padding:7px 4px; font-size:14px; vertical-align:top; }}
td.st {{ width:24px; font-weight:800; }} tr.ok td.st {{ color:#15803d; }} tr.bad td {{ color:#c2410c; }}
.m {{ font-family: Consolas, monospace; font-size:12px; direction:ltr; text-align:left; }}
</style></head><body><div class="wrap">
<h1>گزارش Unit Test — جمع‌کنندهٔ کانفیگ</h1>
<p class="sub">تاریخ اجرا: {fa(datetime.now().strftime("%Y-%m-%d %H:%M"))} • مرورگر: {esc(Env.browser_label)} • شبکه: کاملاً بسته (آفلاین)</p>
<div class="summary">
<div class="box big"><div class="v">{"همه قبول ✓" if all_ok else "رد شد ✗"}</div><div class="l">نتیجهٔ کلی</div></div>
<div class="box"><div class="v">{fa(ok)} / {fa(len(records))}</div><div class="l">تست‌های قبول‌شده</div></div>
<div class="box"><div class="v">{fa(len(order))}</div><div class="l">گروه تست</div></div>
<div class="box"><div class="v">{fa(f"{seconds:.1f}")} ثانیه</div><div class="l">زمان کل</div></div>
</div>{"".join(sections)}</div></body></html>'''
    REPORT_DIR.mkdir(exist_ok=True)
    out = REPORT_DIR / "unit_report.html"
    out.write_text(page, encoding="utf-8")
    return out


def main():
    print(f"{BOLD}Config Collector - Unit Tests{RESET}")
    print(DIM + "=" * 44 + RESET)
    Env.html = find_html()
    print(f"{DIM}Testing: {Env.html}{RESET}")
    ensure_playwright()
    from playwright.sync_api import sync_playwright

    started = time.perf_counter()
    Env.pw = sync_playwright().start()
    try:
        Env.browser, name = launch_browser(Env.pw)
        Env.browser_label = f"{name} {Env.browser.version}"
        print(f"{DIM}Browser: {Env.browser_label}  |  network: blocked{RESET}\n")
        context = Env.browser.new_context()
        # unit tests must never touch the internet
        context.route("**/*", lambda route: route.continue_() if route.request.url.startswith(("file:", "data:"))
                      else route.abort("internetdisconnected"))
        Env.page = context.new_page()
        Env.page.goto(Env.html.as_uri())
        Env.page.wait_for_selector("#fetchBtn")

        suite = unittest.defaultTestLoader.loadTestsFromModule(sys.modules[__name__])
        runner = unittest.TextTestRunner(stream=sys.stdout, resultclass=RecordingResult, verbosity=0)
        result = runner.run(suite)
    finally:
        try:
            if Env.browser:
                Env.browser.close()
        finally:
            Env.pw.stop()
    seconds = time.perf_counter() - started

    report = write_report(result.records, seconds)
    passed = sum(1 for r in result.records if r[3] == "ok")
    color = GREEN if result.wasSuccessful() else RED
    print(f"\n{BOLD}{color}{passed}/{len(result.records)} unit tests passed{RESET}  in {seconds:.1f}s")
    print(f"Report: {report}")
    if "--no-open" not in ARGS:
        try:
            webbrowser.open(report.as_uri())
        except Exception:
            pass
    pause_before_exit(0 if result.wasSuccessful() else 1)


if __name__ == "__main__":
    main()
