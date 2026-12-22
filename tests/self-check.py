"""Offline UI checks. Install Playwright and Chromium, or set BROWSER_CHANNEL to msedge."""
import json
import os
from pathlib import Path
import unittest

try:
    from playwright.sync_api import sync_playwright
except ImportError:
    sync_playwright = None

PAGE = (Path(__file__).resolve().parents[1] / 'docs' / 'self-check.html').as_uri()
SECRET = '内部测试-负责人甲-<img src=x onerror=alert(1)>'


@unittest.skipUnless(sync_playwright, 'Install Playwright and its Chromium to check the enterprise UI')
class SelfCheck(unittest.TestCase):
    def setUp(self):
        runner = sync_playwright().start()
        self.addCleanup(runner.stop)
        channel = os.environ.get('BROWSER_CHANNEL')
        if not channel and os.name == 'nt' and not Path(runner.chromium.executable_path).is_file():
            channel = 'msedge'
        browser = runner.chromium.launch(headless=True, channel=channel,
                                         args=['--disable-sync', '--disable-background-networking'])
        self.addCleanup(browser.close)
        self.page = browser.new_page(offline=True, locale='zh-CN', accept_downloads=True)
        self.errors, self.downloads, self.remote = [], [], []
        self.page.on('pageerror', lambda e: self.errors.append(str(e)))
        self.page.on('download', lambda item: self.downloads.append(item))
        self.page.on('request', lambda req: self.remote.append(req.url)
                     if req.url.startswith(('http:', 'https:')) else None)
        self.page.goto(PAGE)

    def tearDown(self):
        self.assertEqual(self.remote, [])
        self.assertEqual(self.errors, [])

    def download(self):
        preview = self.page.text_content('#json')
        with self.page.expect_download() as event:
            self.page.click('#download')
        saved = event.value
        self.assertTrue(saved.suggested_filename.endswith('.json'))
        self.assertNotIn(SECRET, saved.suggested_filename)
        self.assertEqual(saved.path().read_text('utf-8'), preview)
        return json.loads(preview)

    def test_private_and_public_exports(self):
        p = self.page
        p.click('#receipt')
        self.assertFalse(p.is_visible('#preview'))
        p.select_option('#issue', 'exposure')
        p.fill('#day', '2026-06-08')
        p.fill('#facts', '    ')
        p.click('#receipt')
        self.assertFalse(p.is_visible('#preview'))
        for field in ('facts', 'temporary', 'owner', 'funding', 'measure', 'plan', 'record', 'reward'):
            p.fill('#' + field, SECRET)
        p.fill('#due', '2026-07-31')
        p.select_option('#scope', 'partial')
        p.select_option('#verification', 'photo')
        p.select_option('#phase', 'repaired')
        p.select_option('#outcome', 'improved')
        self.assertIn('目标工况仍待核对', p.text_content('#hint'))
        p.click('#ledger')
        self.assertEqual(p.locator('#entries img').count(), 0)
        self.assertEqual(self.downloads, [])
        internal = self.download()
        self.assertEqual(internal['kind'], 'workplace-ledger')
        self.assertEqual(list(internal['内部自查记录'].values()).count(SECRET), 8)
        p.click('#receipt')
        self.assertNotIn(SECRET, p.text_content('#preview'))
        for warning in ('照片', '目标工况仍待核对', '不能据此认定现场安全', '无需其认可'):
            self.assertIn(warning, p.text_content('#notice'))
        p.click('#back')
        self.assertEqual(len(self.downloads), 1)
        p.click('#receipt')
        self.assertEqual(self.download(), {
            'kind': 'workplace-receipt', 'version': 1, 'issue': 'exposure', 'phase': 'repaired',
            'day': '2026-06-08', 'scope': 'partial', 'verification': 'photo', 'outcome': 'improved',
        })
        self.assertEqual(len(self.downloads), 2)
        self.assertEqual(p.evaluate('localStorage.length + sessionStorage.length'), 0)
        p.reload()
        self.assertEqual(p.input_value('#facts'), '')
        self.assertEqual(p.input_value('#owner'), '')

    def test_conflicting_claim_kept_as_private_draft(self):
        p = self.page
        p.set_viewport_size({'width': 320, 'height': 570})
        p.select_option('#issue', 'exposure')
        p.fill('#facts', SECRET)
        p.select_option('#phase', 'reviewed')
        p.select_option('#outcome', 'improved')
        self.assertIn('尚未核验', p.text_content('#checkNow'))
        self.assertIn('内部草稿', p.text_content('#hint'))
        p.click('#receipt')
        self.assertFalse(p.is_visible('#preview'))
        self.assertEqual('checkNow', p.evaluate('document.activeElement.id'))
        p.click('#ledger')
        self.assertEqual('下载内部草稿', p.text_content('#download'))
        draft = self.download()['内部自查记录']
        self.assertIn('草稿', draft['目前进展'])
        self.assertIn('观察到改善', draft['核验结果'])
        self.assertIn('尚未核验', draft['核验结果'])
        self.assertEqual(SECRET, draft['现场情况'])
        self.assertEqual('improved', p.input_value('#outcome'))
        p.select_option('#phase', 'repaired')
        p.click('#receipt')
        self.assertFalse(p.is_visible('#preview'))
        self.assertIn('待确认', p.text_content('#checkNow'))
        p.select_option('#outcome', 'pending')
        for scope in ('current', 'partial'):
            p.select_option('#scope', scope)
            p.click('#receipt')
            self.assertFalse(p.is_visible('#preview'))
            self.assertIn('复核范围', p.text_content('#checkNow'))
        p.select_option('#scope', 'unspecified')
        p.click('#receipt')
        self.assertIn('效果待确认', p.text_content('#notice'))
        self.assertNotIn(SECRET, p.text_content('#preview'))
        self.assertEqual('pending', self.download()['outcome'])
        self.assertEqual(len(self.downloads), 2)

    def test_failed_observation_and_condition_plan(self):
        p = self.page
        p.select_option('#outcome', 'failed')
        self.assertTrue(p.text_content('#hint').startswith('问题仍在或复发。先控制风险'))
        p.select_option('#issue', 'equipment')
        p.fill('#facts', '接报防护罩松动。')
        p.fill('#due', '2001-01-01')
        p.select_option('#phase', 'reviewed')
        self.assertIn('先控制风险', p.text_content('#checkNow'))
        p.select_option('#phase', 'reported')
        p.click('#receipt')
        self.assertIn('先控制风险', p.text_content('#notice'))
        self.assertEqual('failed', self.download()['outcome'])
        p.select_option('#outcome', 'pending')
        p.select_option('#phase', 'planned')
        self.assertIn('计划日期已过', p.text_content('#hint'))
        p.select_option('#phase', 'controlled')
        self.assertIn('剩余风险', p.text_content('#hint'))
        p.select_option('#phase', 'reviewed')
        p.select_option('#verification', 'test')
        p.select_option('#scope', 'current')
        p.select_option('#outcome', 'improved')
        self.assertIn('补记核验依据', p.text_content('#hint'))
        p.fill('#record', '已有设备核验记录，安排下月复查。')
        self.assertIn('若问题再次出现', p.text_content('#hint'))
        p.click('#receipt')
        self.assertIn('不能据此认定现场安全', p.text_content('#notice'))
        self.assertEqual('improved', self.download()['outcome'])

    def test_actual_and_plan_dates_are_different(self):
        p = self.page
        p.select_option('#issue', 'equipment')
        p.fill('#facts', '已反映工位问题。')
        p.fill('#day', '2099-01-01')
        self.assertIn('不能晚于今天', p.text_content('#dayError'))
        for button in ('#ledger', '#receipt'):
            p.click(button)
            self.assertFalse(p.is_visible('#preview'))
        self.assertEqual(self.downloads, [])
        p.fill('#day', '2025-11-14')
        p.fill('#due', '2099-01-01')
        self.assertEqual('', p.text_content('#dayError'))
        p.click('#ledger')
        self.assertEqual('2099-01-01', self.download()['内部自查记录']['计划完成日期'])
        p.click('#receipt')
        report = self.download()
        self.assertEqual('2025-11-14', report['day'])
        self.assertNotIn('2099-01-01', json.dumps(report))

    def test_responsive_and_values(self):
        p = self.page
        p.fill('#facts', '岗位情况待核实')
        for width in (320, 390, 768, 1366):
            p.set_viewport_size({'width': width, 'height': 710})
            p.select_option('#issue', 'equipment')
            p.click('#receipt')
            self.assertTrue(p.is_visible('#preview'))
            self.assertTrue(p.evaluate('document.documentElement.scrollWidth <= innerWidth'))
            self.assertTrue(p.locator('dialog').evaluate('el => el.scrollWidth <= el.clientWidth'))
            p.click('#back')
        p.evaluate("document.querySelector('#issue').add(new Option('新内容', 'unexpected', true, true))")
        p.click('#receipt')
        self.assertFalse(p.is_visible('#preview'))
        self.assertEqual(self.downloads, [])


if __name__ == '__main__':
    unittest.main(verbosity=2)
