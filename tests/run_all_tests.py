# -*- coding: utf-8 -*-
"""
اجرای همهٔ تست‌ها: اول Unit Test، بعد End-to-End Test.
روی این فایل دوبار کلیک کنید. در آخر هر دو گزارش در مرورگر باز می‌شوند.
"""
import os
import subprocess
import sys
import webbrowser
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass
if os.name == "nt":
    os.system("")

GREEN, RED, BOLD, RESET = "\033[92m", "\033[91m", "\033[1m", "\033[0m"
HERE = Path(__file__).resolve().parent
extra = [a for a in sys.argv[1:] if a not in ("--no-pause", "--no-open")]

steps = [("Unit tests", "run_unit_tests.py"), ("End-to-End tests", "run_e2e_tests.py")]
results = []
for title, script in steps:
    print(f"\n{BOLD}########  {title}  ########{RESET}\n")
    code = subprocess.run([sys.executable, str(HERE / script), "--no-pause", "--no-open", *extra], cwd=str(HERE)).returncode
    results.append((title, code == 0))

print(f"\n{BOLD}======== SUMMARY ========{RESET}")
for title, ok in results:
    print(f"  [{GREEN + 'PASS' if ok else RED + 'FAIL'}{RESET}] {title}")
all_ok = all(ok for _, ok in results)
print(f"\n{BOLD}{GREEN + 'ALL TESTS PASSED' if all_ok else RED + 'SOME TESTS FAILED'}{RESET}")

reports = [HERE / "reports" / "unit_report.html", HERE / "reports" / "e2e_report.html"]
for r in reports:
    if r.is_file():
        print(f"Report: {r}")
        if "--no-open" not in sys.argv:
            try:
                webbrowser.open(r.as_uri())
            except Exception:
                pass

if sys.stdin and sys.stdin.isatty() and "--no-pause" not in sys.argv:
    try:
        input("\nPress Enter to close...")
    except EOFError:
        pass
sys.exit(0 if all_ok else 1)
