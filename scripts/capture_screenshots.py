# ruff: noqa: E702
"""Take the screenshots used in the final report and user manual:  python scripts/capture_screenshots.py

Starts the portal on a free local port with throwaway databases (a copy of the dataset sign-ins and records, a new document store and upload folder) and the AI models switched off,
so nothing in the real data changes and no outside service is called. Needs Playwright and a browser. Writes docs/report_screenshots/*.png.
"""
import csv
import os
import socket
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
os.environ.update(PRANA_LLM="0", PRANA_EXTRACT_AI="0", PRANA_MEDGEMMA_ENABLED="0")
OUT = ROOT / "docs" / "report_screenshots"


def main() -> int:
    tmp = Path(tempfile.mkdtemp())
    subprocess.run([sys.executable, str(ROOT / "scripts" / "export_seed_db.py"), "--out", str(tmp / "app.db")], check=True)

    import uvicorn
    from playwright.sync_api import sync_playwright
    from sqlalchemy import create_engine

    from prana.api import risk_routes, server
    from prana.data import db, docstore

    db.use_engine(create_engine(f"sqlite:///{(tmp / 'app.db').as_posix()}", future=True, connect_args={"check_same_thread": False}))
    db.init_db()
    docstore.use_engine(create_engine(f"sqlite:///{(tmp / 'docs.db').as_posix()}", future=True, connect_args={"check_same_thread": False}))
    docstore.KEY_FILE = tmp / "key"
    risk_routes.UPLOAD_DIR = tmp / "uploads"
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0)); port = s.getsockname()[1]
    srv = uvicorn.Server(uvicorn.Config(server.app, host="127.0.0.1", port=port, log_level="error"))
    threading.Thread(target=srv.run, daemon=True).start()
    while not srv.started:
        time.sleep(0.1)
    site = f"http://127.0.0.1:{port}"
    OUT.mkdir(parents=True, exist_ok=True)

    def shot(pg, name, selector=None, full=False):
        pg.wait_for_timeout(1400)
        pg.evaluate("document.querySelectorAll('.chat-fab').forEach(e => e.style.display = 'none')")
        if selector:
            pg.evaluate("document.querySelectorAll('.topbar').forEach(e => e.style.position = 'static')")
            pg.locator(selector).first.screenshot(path=str(OUT / f"{name}.png"))
        else:
            pg.screenshot(path=str(OUT / f"{name}.png"), full_page=full)
        print("shot", name)

    with sync_playwright() as p:
        for kw in ({}, {"channel": "msedge"}, {"channel": "chrome"}):
            try:
                browser = p.chromium.launch(**kw); break
            except Exception:      # noqa: BLE001
                browser = None
        dark = "try { localStorage.setItem('prana-theme', 'dark') } catch (e) {}"      # the report shows the portal in dark mode
        ctx = browser.new_context(viewport={"width": 1280, "height": 860}, device_scale_factor=1.25, color_scheme="dark")
        ctx.add_init_script(dark)
        pg = ctx.new_page()
        pg.goto(site); shot(pg, "01_landing")
        pg.click("text=Sign in >> nth=0"); pg.wait_for_selector("#pid"); shot(pg, "02_sign_in")
        pg.click("text=Forgot your password?"); shot(pg, "03_forgot_password")

        # the project patient PC0001, signed in with the temporary password from the project's own sheet (read here, never printed); everything happens in the throwaway copy
        with open(ROOT / "data" / "credentials_ISSUE_ONCE.csv", encoding="utf-8") as f:
            password = next(r["temporary_password"] for r in csv.DictReader(f) if r["patient_id"] == "PC0001")
        pg.goto(site); pg.reload(); pg.click("text=Sign in >> nth=0"); pg.wait_for_selector("#pid")
        pg.fill("#pid", "PC0001"); pg.fill("#pwd", password); pg.click("button[type=submit]"); pg.wait_for_selector(".topbar")
        shot(pg, "10_home_top")
        pg.wait_for_selector(".bm3[data-ready]", timeout=90000)
        pg.click(".bm3-btn >> text=Auto-rotate"); pg.click(".bm3-btn >> text=Whole body"); pg.click(".bm3-btn >> text=Auto-rotate")
        shot(pg, "11_home_scores", ".bm-scores"); shot(pg, "12_anatomy", ".bm-grid")
        pg.click(".bm-pick >> text=Lungs"); pg.click(".bm3-btn >> text=Look closer"); shot(pg, "13_anatomy_closer", ".bm-stage3")
        for route, name in (("records/trends", "20_trends"), ("records/labs", "21_labs"), ("insights/outlook", "22_outlook"), ("insights/analytics", "23_analytics"), ("clinical/statistics", "24_clinical"),
                            ("how/architecture", "25_architecture"), ("how/models", "26_models")):
            pg.goto(f"{site}/#/{route}"); pg.wait_for_selector("main .page"); shot(pg, name)
        pg.goto(f"{site}/#/upload"); pg.wait_for_selector(".up-drop"); shot(pg, "32_upload")
        pg.set_input_files("#up-file", str(ROOT / "sample_documents" / "H1_PCOS_hormone_panel_testosterone_LH_FSH.pdf")); pg.wait_for_selector(".review .rv-table", timeout=90000)
        shot(pg, "33_review")
        pg.click("text=Save and confirm these values"); pg.wait_for_selector(".rv-msg.ok"); shot(pg, "34_review_saved")
        pg.goto(f"{site}/#/"); pg.wait_for_selector("#help-home", timeout=30000); shot(pg, "35_help_after_upload", "#help-home")
        pg.goto(f"{site}/#/account"); pg.wait_for_selector("#ac-security"); shot(pg, "40_account")
        pg.click("#ac-security summary >> text=Recovery codes"); shot(pg, "41_security", "#ac-security")
        ctx.close()

        # a new person: create an account and see the recovery codes, then the male reference body from an uploaded report
        ctx = browser.new_context(viewport={"width": 1280, "height": 900}, device_scale_factor=1.25, color_scheme="dark")
        ctx.add_init_script(dark)
        pg = ctx.new_page()
        pg.goto(site); pg.click("text=Create account >> nth=0"); pg.wait_for_selector("#rg-pw")
        pg.fill("#rg-name", "Ravi Demo"); pg.fill("#rg-pw", "a-long-demo-password-1"); pg.fill("#rg-pw2", "a-long-demo-password-1"); shot(pg, "30_create_account")
        pg.click("text=Create my account"); pg.wait_for_selector(".rc-panel"); shot(pg, "31_recovery_codes")
        pg.check("#rc-ok"); pg.click(".rc-panel >> text=I have saved them, continue"); pg.wait_for_selector(".steps")
        pg.goto(f"{site}/#/upload"); pg.wait_for_selector(".up-drop")
        pg.set_input_files("#up-file", str(ROOT / "sample_documents" / "A1_Ravi_lab_report_blood_sugar_and_cholesterol.pdf")); pg.wait_for_selector(".review .rv-table", timeout=90000)
        pg.click("text=Save and confirm these values"); pg.wait_for_selector(".rv-msg.ok")
        pg.goto(f"{site}/#/"); pg.wait_for_selector(".bm3[data-ready]", timeout=90000); shot(pg, "36_anatomy_male", ".bm-grid")
        ctx.close(); browser.close()
    srv.should_exit = True
    return 0


if __name__ == "__main__":
    sys.exit(main())
