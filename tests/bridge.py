"""Exercise both local pages in Edge. Run python -B tests/bridge.py with Playwright."""
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

try:
    from playwright.sync_api import expect, sync_playwright
except ImportError:
    sync_playwright = None


DOCS = Path(__file__).resolve().parents[1] / "docs"
DAY = "2025-06-08"
INTERNAL = "内部负责人甲"
PRIVATE = "夜班开机时有粉尘，已口头反映。"


@unittest.skipUnless(sync_playwright, "Install Playwright and Edge to run the offline bridge test")
class OfflineBridge(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name)
        runner = sync_playwright().start()
        self.addCleanup(runner.stop)
        browser = runner.chromium.launch(
            channel=os.getenv("BROWSER_CHANNEL", "msedge"), headless=True,
            args=["--disable-sync", "--disable-background-networking"],
        )
        self.addCleanup(browser.close)
        self.context = browser.new_context(accept_downloads=True, offline=True, locale="zh-CN")
        self.addCleanup(self.context.close)
        self.context.set_default_timeout(5000)
        self.context.set_default_navigation_timeout(30000)
        self.requests, self.errors = [], []
        self.context.on("request", lambda r: self.requests.append(r.url)
                        if r.url.startswith(("https:", "http:")) else None)
        self.context.on("page", lambda p: p.on("pageerror", lambda e: self.errors.append(str(e))))
        self.context.add_init_script("""
          window.writes = 0;
          const original = Storage.prototype.setItem;
          Storage.prototype.setItem = function (...args) {
            window.writes++;
            return original.apply(this, args);
          };
        """)

    def check_storage(self, page):
        self.assertEqual(page.evaluate(
            "async () => [window.writes, localStorage.length, sessionStorage.length,"
            " (await indexedDB.databases()).length]"), [0, 0, 0, 0])
        self.assertFalse(self.context.cookies())
        self.assertFalse(self.requests)
        self.assertFalse(self.errors)

    def save_file(self, page, button):
        with page.expect_download() as download:
            page.click(button)
        dest = self.folder / download.value.suggested_filename
        self.assertEqual(dest.suffix, ".json")
        download.value.save_as(dest)
        return dest, json.loads(dest.read_text("utf-8"))

    def test_night_shift(self):
        company = self.context.new_page()
        company.goto((DOCS / "self-check.html").as_uri())
        company.select_option("#issue", "exposure")
        company.fill("#day", DAY)
        company.fill("#facts", "接报夜班开机时三号台附近有粉尘。")
        company.fill("#owner", INTERNAL)
        company.fill("#temporary", "隔离该工位，安排替代岗位。")
        company.fill("#measure", "维护除尘设备。")
        company.fill("#record", "仅有白班停机照，待核夜班工况。")
        for key, value in [("phase", "repaired"), ("scope", "partial"),
                           ("verification", "photo"), ("outcome", "improved")]:
            company.select_option("#" + key, value)
        company.click("#ledger")
        ledger, details = self.save_file(company, "#download")
        self.assertIn(INTERNAL, json.dumps(details, ensure_ascii=False))
        company.click("#receipt")
        receipt, report = self.save_file(company, "#download")
        self.assertEqual(report, {
            "kind": "workplace-receipt", "version": 1, "day": DAY, "issue": "exposure",
            "phase": "repaired", "scope": "partial", "verification": "photo", "outcome": "improved",
        })
        self.check_storage(company)

        with self.context.expect_page() as popup:
            company.click('a[href="follow.html"]')
        person = popup.value
        person.wait_for_url((DOCS / "follow.html").as_uri())
        self.assertTrue(person.evaluate("window.opener === null"))
        person.click("#safe")
        person.select_option("#issue", "exposure")
        person.select_option("#phase", "oral")
        person.click("#notes > summary")
        person.fill("#note", PRIVATE)
        person.fill("#happened", DAY)
        person.fill("#review", "2099-01-01")  # A future follow-up date is allowed.
        person.click("#remember")
        expect(person.locator("#log li")).to_have_count(1)
        person.click("#showReceipt")
        bad = self.folder / "extra-field.json"
        bad.write_text(json.dumps({**report, "owner": INTERNAL}), encoding="utf-8")
        for path in (ledger, bad):
            # An invalid selection must also invalidate a previously previewed receipt.
            person.set_input_files("#receipt", receipt)
            expect(person.locator("#preview")).to_be_visible()
            person.set_input_files("#receipt", path)
            expect(person.locator("#notice")).to_contain_text("未导入")
            expect(person.locator("#preview")).to_be_hidden()
            expect(person.locator("#log li")).to_have_count(1)
            self.assertNotIn(INTERNAL, person.text_content("body"))
        person.set_input_files("#receipt", receipt)
        expect(person.locator("#preview")).to_be_visible()
        expect(person.locator("#preview")).to_contain_text("照片")
        expect(person.locator("#log li")).to_have_count(1)
        expect(person.locator("#phase")).to_have_value("oral")
        person.click("#accept")
        self.check_assessment(person)
        person.click("#history > summary")
        personal, archive = self.save_file(person, "#save")
        self.assertEqual(archive["kind"], "personal-workplace")
        self.assertEqual(len(archive["records"]), 2)
        first, second = archive["records"]
        self.assertEqual((first["phase"], first["note"], first["receipt"]), ("oral", PRIVATE, None))
        self.assertEqual((second["phase"], second["receipt"]), ("claimed", report))
        self.assertNotIn(INTERNAL, personal.read_text("utf-8"))
        self.assertNotIn(PRIVATE, company.text_content("body"))
        self.check_storage(person)

        person.reload()
        person.click("#safe")
        expect(person.locator("#log li")).to_have_count(0)
        expect(person.locator("#restoreBox")).to_be_visible()
        person.set_input_files("#restore", ledger)
        expect(person.locator("#notice")).to_contain_text("未导入")
        expect(person.locator("#log li")).to_have_count(0)
        person.set_input_files("#restore", personal)
        expect(person.locator("#log li")).to_have_count(2)
        self.check_assessment(person)
        self.assertIn(PRIVATE, person.text_content("#log"))
        self.assertIn("2099-01-01", person.text_content("#log"))

        # Reset must also erase the hidden history nodes, even after a file restore.
        person.once("dialog", lambda prompt: prompt.accept())
        person.click("#clear")
        person.click("#safe")
        person.click("#history > summary")
        expect(person.locator("#log li")).to_have_count(0)
        self.assertNotIn(PRIVATE, person.text_content("body"))

        # A future observation smuggled into the nested receipt must be rejected.
        second["day"] = second["receipt"]["day"] = "2099-01-01"
        forged = self.folder / "future-receipt.json"
        forged.write_text(json.dumps(archive), encoding="utf-8")
        person.set_input_files("#restore", forged)
        expect(person.locator("#notice")).to_contain_text("未导入")
        expect(person.locator("#log li")).to_have_count(0)
        self.check_storage(person)

    def check_assessment(self, person):
        expect(person.locator("#phase")).to_have_value("oral")
        expect(person.locator("#lastReply")).to_contain_text("企业自述")
        expect(person.locator("#source")).to_contain_text("已经口头说过")
        expect(person.locator("#path")).to_contain_text("效果待核")
        expect(person.locator("#next")).to_contain_text("企业")
        expect(person.locator("#why")).to_contain_text("照片")
        expect(person.locator("#risk")).to_be_checked()
        expect(person.locator("#drafts")).to_be_hidden()
        expect(person.locator("#log li")).to_have_count(2)


if __name__ == "__main__":
    unittest.main(verbosity=2)
