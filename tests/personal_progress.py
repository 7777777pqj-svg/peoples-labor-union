"""Run with python -B tests/personal_progress.py. Only synthetic data in offline browser contexts."""
import json
import os
from pathlib import Path
import unittest

from playwright.sync_api import expect, sync_playwright


PAGE = (Path(__file__).resolve().parents[1] / "docs" / "follow.html").as_uri()
EARLIER = {
    "kind": "workplace-receipt", "version": 1, "day": "2025-12-01",
    "issue": "exposure", "phase": "reviewed", "scope": "current",
    "verification": "test", "outcome": "improved",
}
LEGACY = {
    "kind": "personal-workplace", "version": 1, "issue": "exposure", "paused": False,
    "records": [{"day": "2025-12-03", "recorded": "2025-12-04", "phase": "planned",
                 "note": "已答应检查。", "review": "", "receipt": None}],
}
PRIVATE = "夜班又有粉尘。房租快到期，不想让单位知道。"


class PersonalProgress(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        driver = sync_playwright().start()
        cls.addClassCleanup(driver.stop)
        cls.browser = driver.chromium.launch(
            channel=os.getenv("BROWSER_CHANNEL", "msedge"), headless=True,
            args=["--disable-sync", "--disable-background-networking"],
        )
        cls.addClassCleanup(cls.browser.close)

    def setUp(self):
        self.ctx = self.browser.new_context(
            offline=True, accept_downloads=True, locale="zh-CN", has_touch=True,
            is_mobile=True, viewport={"width": 390, "height": 844},
        )
        self.addCleanup(self.ctx.close)
        self.ctx.set_default_timeout(5000)
        self.ctx.set_default_navigation_timeout(30000)
        self.external, self.errors, self.downloads = [], [], []
        self.expected_downloads = 0
        # Edge opens its own edge://downloads-hub when a requested file is saved.
        self.ctx.on("request", lambda req: self.external.append(req.url)
                    if req.url.startswith(("http:", "https:", "ftp:")) else None)
        self.p = self.ctx.new_page()
        self.p.on("popup", lambda page: self.external.append("popup"))
        self.p.on("websocket", lambda ws: self.external.append(ws.url))
        self.p.on("pageerror", lambda e: self.errors.append(str(e)))
        self.p.on("download", lambda item: self.downloads.append(item))
        self.p.goto(PAGE)
        self.p.click("#safe")

    def tearDown(self):
        self.assertEqual(self.errors, [])
        self.assertEqual(self.external, [])
        self.assertEqual(len(self.downloads), self.expected_downloads)
        self.assertEqual(self.ctx.cookies(), [])
        self.assertEqual(self.p.evaluate(
            "async () => [localStorage.length, sessionStorage.length, (await indexedDB.databases()).length]"
        ), [0, 0, 0])

    def select(self, phase):
        self.p.select_option("#issue", "exposure")
        self.p.select_option("#phase", phase)

    def upload(self, selector, obj):
        self.p.set_input_files(selector, {
            "name": "synthetic.json", "mimeType": "application/json",
            "buffer": json.dumps(obj, ensure_ascii=False).encode("utf-8"),
        })

    def preview(self, receipt):
        self.p.click("#showReceipt")
        self.upload("#receipt", receipt)
        expect(self.p.locator("#preview")).to_be_visible()

    def history(self):
        if not self.p.is_visible("#save"):
            self.p.click("#count")

    def export(self):
        self.history()
        self.expected_downloads += 1
        with self.p.expect_download() as event:
            self.p.click("#save")
        return json.loads(event.value.path().read_text("utf-8"))

    def restore(self, obj):
        self.p.reload()
        self.p.click("#safe")
        self.upload("#restore", obj)
        expect(self.p.locator("#notice")).to_contain_text("已恢复个人记录")
        expect(self.p.locator("#risk")).to_be_checked()
        expect(self.p.locator("#drafts")).to_be_hidden()

    def check_recurrence(self):
        p = self.p
        expect(p.locator("#phase")).to_have_value("again")
        expect(p.locator("#next")).to_contain_text("危险")
        expect(p.locator("#why")).to_contain_text("避险")
        expect(p.locator("#path")).not_to_contain_text("本人见到改善")
        expect(p.locator("#lastReply")).to_contain_text("企业自述")
        expect(p.locator("#drafts")).to_be_hidden()

    def test_recorded_recurrence_survives_earlier_company_claim(self):
        p = self.p
        self.select("again")
        p.uncheck("#risk")
        p.click("#notes > summary")
        p.fill("#happened", "2025-12-03")
        p.fill("#note", PRIVATE)
        p.click("#remember")
        self.preview(EARLIER)
        expect(p.locator("#log li")).to_have_count(1)
        p.click("#accept")
        self.check_recurrence()
        first = self.export()
        self.assertEqual(first["records"][1]["receipt"], EARLIER)
        self.restore(first)
        self.check_recurrence()
        p.click("#notes > summary")
        p.fill("#note", "夜里还是很呛。")
        p.click("#remember")
        self.check_recurrence()
        entries = self.export()["records"]
        self.assertEqual(entries[:2], first["records"])
        self.assertEqual((entries[2]["phase"], entries[2]["note"], entries[2]["receipt"]),
                         ("again", "夜里还是很呛。", None))
        p.select_option("#phase", "improved")
        expect(p.locator("#next")).to_contain_text("危险")
        p.click("#remember")
        expect(p.locator("#path")).to_contain_text("本人见到改善")
        expect(p.locator("#log li")).to_have_count(4)
        expect(p.locator("#log")).to_contain_text(PRIVATE)

    def test_unrecorded_recurrence_cannot_be_overwritten(self):
        p = self.p
        self.select("again")
        p.uncheck("#risk")
        self.preview(EARLIER)
        p.click("#accept")
        self.check_recurrence()
        expect(p.locator("#notice")).to_contain_text("还没保存")
        expect(p.locator("#log li")).to_have_count(1)
        self.history()
        p.once("dialog", lambda dialog: dialog.dismiss())
        p.click("#save")
        self.assertFalse(self.downloads)
        p.click("#notes > summary")
        p.fill("#note", PRIVATE)
        p.click("#remember")
        self.check_recurrence()
        entries = self.export()["records"]
        self.assertEqual(len(entries), 2)
        self.assertEqual((entries[1]["phase"], entries[1]["note"]), ("again", PRIVATE))
        self.assertIsNone(entries[1]["receipt"])

    def test_no_default_statement_and_correction_keeps_history(self):
        p = self.p
        for selector in ("#issue", "#phase"):
            expect(p.locator(selector)).to_have_value("")
        expect(p.locator("#remember")).to_be_disabled()
        p.select_option("#issue", "equipment")
        expect(p.locator("#remember")).to_be_disabled()
        p.select_option("#issue", "")
        p.select_option("#phase", "oral")
        expect(p.locator("#remember")).to_be_disabled()
        expect(p.locator("#log li")).to_have_count(0)
        p.select_option("#issue", "equipment")
        p.click("#remember")
        p.once("dialog", lambda dialog: dialog.dismiss())
        p.select_option("#issue", "exposure")
        expect(p.locator("#issue")).to_have_value("equipment")
        p.once("dialog", lambda dialog: dialog.accept())
        p.select_option("#issue", "exposure")
        p.select_option("#phase", "unsure")
        p.click("#remember")
        data = self.export()
        self.assertEqual(data["issue"], "exposure")
        self.assertEqual([entry["phase"] for entry in data["records"]], ["oral", "unsure"])

    def test_urgent_archive_v2_is_explicit_and_survives_restore(self):
        p = self.p
        self.select("planned")
        p.check("#due")
        p.click("#remember")
        data = self.export()
        self.assertEqual((data["version"], data["urgency"]), (2, "pending"))
        self.restore(data)
        expect(p.locator("#due")).to_be_checked()
        expect(p.locator("#next")).to_contain_text("伤情和期限")
        expect(p.locator("#limits")).to_be_visible()
        p.uncheck("#risk")
        expect(p.locator("#drafts")).to_be_hidden()
        p.uncheck("#due")
        clear = self.export()
        self.assertEqual(clear["urgency"], "clear")
        self.restore(clear)
        expect(p.locator("#due")).not_to_be_checked()
        expect(p.locator("#recheck")).to_be_hidden()
        p.reload()
        p.click("#safe")
        p.check("#due")
        self.upload("#restore", clear)
        expect(p.locator("#notice")).to_contain_text("已恢复")
        expect(p.locator("#due")).to_be_checked()

    def test_legacy_archive_rechecks_unknown_urgency(self):
        p = self.p
        self.restore(LEGACY)
        expect(p.locator("#recheck")).to_be_visible()
        p.uncheck("#risk")
        expect(p.locator("#drafts")).to_be_hidden()
        unknown = self.export()
        self.assertEqual((unknown["version"], unknown["urgency"]), (2, "unknown"))
        self.restore(unknown)
        p.click("#yesUrgent")
        expect(p.locator("#due")).to_be_checked()
        expect(p.locator("#limits")).to_be_visible()
        self.restore(LEGACY)
        p.click("#noUrgent")
        expect(p.locator("#recheck")).to_be_hidden()
        self.assertEqual(self.export()["urgency"], "clear")
        p.reload()
        p.click("#safe")
        self.upload("#restore", {**unknown, "urgency": False})
        expect(p.locator("#notice")).to_contain_text("未导入")
        expect(p.locator("#log li")).to_have_count(0)

    def test_pause_is_local_and_private_note_never_enters_draft(self):
        p = self.p
        self.select("oral")
        p.click("#notes > summary")
        p.fill("#note", PRIVATE)
        p.click("#remember")
        self.assertEqual(p.text_content("#short"), "")
        self.assertEqual(p.text_content("#letter"), "")
        p.uncheck("#risk")
        p.click("#drafts > summary")
        self.assertNotIn(PRIVATE, p.text_content("#drafts"))
        self.assertNotIn("房租", p.text_content("#letter"))
        self.preview(EARLIER)
        self.history()
        p.click("#pause")
        expect(p.locator("#notice")).to_contain_text("本机跟进不受影响")
        for selector in ("#preview", "#drafts"):
            expect(p.locator(selector)).to_be_hidden()
        for selector in ("#phase", "#issue", "#remember", "#showReceipt"):
            expect(p.locator(selector)).to_be_disabled()
        expect(p.locator("#help")).to_be_visible()
        data = self.export()
        self.assertTrue(data["paused"])
        self.assertEqual(len(data["records"]), 1)
        self.restore(data)
        expect(p.locator("#remember")).to_be_disabled()
        self.history()
        p.click("#pause")
        expect(p.locator("#remember")).to_be_enabled()
        expect(p.locator("#log")).to_contain_text(PRIVATE)
        p.click("#hideNow")
        expect(p.locator("#log li")).to_have_count(0)
        self.assertNotIn(PRIVATE, p.text_content("body"))

    def test_unverified_legacy_receipt_is_not_personal_confirmation(self):
        p = self.p
        old = {**EARLIER, "verification": "none", "scope": "unspecified"}
        self.preview(old)
        expect(p.locator("#previewText")).to_contain_text("待核对")
        p.click("#decline")
        expect(p.locator("#log li")).to_have_count(0)
        self.preview(old)
        p.click("#accept")
        expect(p.locator("#phase")).to_have_value("")
        expect(p.locator("#path")).to_contain_text("效果待核")
        expect(p.locator("#plan")).to_contain_text("没有核验依据")
        expect(p.locator("#remember")).to_be_disabled()
        data = self.export()
        self.assertEqual(data["records"][0]["receipt"], old)
        self.restore(data)
        expect(p.locator("#phase")).to_have_value("")
        expect(p.locator("#log")).to_contain_text("待核对")


if __name__ == "__main__":
    unittest.main(verbosity=2)
