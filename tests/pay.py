"""Offline checks for novice and pressured users. All data is fictional."""
from pathlib import Path
import unittest,os
from playwright.sync_api import sync_playwright,expect

DOCS=Path(__file__).resolve().parents[1]/'docs'

class Pay(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.runner=sync_playwright().start()
        cls.addClassCleanup(cls.runner.stop)
        cls.browser=cls.runner.chromium.launch(channel=os.environ.get('BROWSER_CHANNEL','msedge'),headless=True,args=['--disable-sync','--disable-background-networking'])
        cls.addClassCleanup(cls.browser.close)

    def setUp(self):
        ctx=self.browser.new_context(offline=True,locale="zh-CN",viewport={"width":375,"height":812})
        self.addCleanup(ctx.close)
        self.p=p=ctx.new_page()
        self.events=[]
        p.on('pageerror',lambda e:self.events.append(str(e)))
        p.on('request',lambda r:self.events.append(r.url) if r.url.startswith(('http:','https:')) else None)
        p.set_default_timeout(5000)
        p.set_default_navigation_timeout(30000)
        p.goto((DOCS/'index.html').as_uri())
        p.click('a[href="pay.html"]')
        self.amount=p.locator('#amount')

    def tearDown(self):
        self.assertEqual(self.events,[])
        self.assertEqual(self.p.evaluate('[localStorage.length, sessionStorage.length]'),[0,0])

    def shot(self,name):
        if os.environ.get('PLU_SCREENSHOTS'):
            self.p.screenshot(path=str(Path(os.environ['PLU_SCREENSHOTS'])/(name+'.png')),full_page=True)

    def test_unknown_partial_and_offer(self):
        p=self.p
        expect(p.locator('#draft')).to_be_hidden()
        p.fill('#expected','6,000')
        expect(self.amount).to_contain_text('还差实收数')
        p.click('#none')
        expect(self.amount).to_contain_text('还差 6,000 元')
        p.click('#promise summary')
        p.fill('#offer','4500')
        p.fill('#day','2099-01-01')
        expect(self.amount).to_contain_text('还差 6,000 元')
        expect(p.locator('#detail')).to_contain_text('1,500 元')
        expect(p.locator('#plan')).to_contain_text('如果 2099-01-01')
        p.fill('#day','2020-01-01')
        expect(p.locator('#plan')).to_contain_text('已过')
        p.fill('#offer','')
        p.fill('#day','')
        p.fill('#paid','4500')
        expect(self.amount).to_contain_text('还差 1,500 元')
        self.assertEqual(p.locator('#fill').evaluate('e=>e.style.width'),'75%')
        self.shot('pay')
        p.fill('#paid','6000')
        expect(self.amount).to_contain_text('差额为 0 元')
        expect(p.locator('#draft')).to_be_hidden()
        self.assertNotIn('结清',p.inner_text('#result'))

    def test_do_not_count_a_promise_twice(self):
        p=self.p
        p.fill('#expected','6000');p.click('#none')
        self.assertIn('先别确认收款',p.inner_text('#detail'))
        p.click('#promise summary')
        p.fill('#offer','1000')
        p.fill('#paid','1000')
        expect(self.amount).to_contain_text('5,000 元')
        self.assertNotIn('4,000',p.inner_text('#result'))
        expect(p.locator('#still')).to_be_visible()
        p.click('#still')
        expect(p.locator('#detail')).to_contain_text('4,000 元')
        p.fill('#paid','6000')
        self.assertNotIn('承诺',p.inner_text('#detail'))
        expect(self.amount).to_contain_text('差额为 0 元')

    def test_uncertain_and_precision(self):
        p=self.p
        p.check('#range')
        p.fill('#expected','６０００．０５')
        p.fill('#paid','4500.04')
        expect(p.locator('#detail')).to_contain_text('有依据')
        p.fill('#high','6200.08')
        expect(self.amount).to_contain_text('1,500.01 至 1,700.04 元')
        expect(p.locator('#track')).to_be_hidden()
        self.shot('pay-range')
        p.fill('#paid','6100')
        expect(self.amount).to_contain_text('0 至 100.08 元')
        expect(p.locator('#detail')).to_contain_text('范围内')
        p.fill('#high','5800')
        expect(self.amount).to_contain_text('下限比上限大')
        p.uncheck('#range')
        expect(self.amount).to_contain_text('实收高于')
        for v in ('-1','1e3','4,50','23.333','NaN','1元','10000000000','<svg>'):
            p.fill('#paid',v)
            expect(self.amount).to_contain_text('还没算')
            expect(p.locator('#message')).to_have_text('')

    def test_signature_and_quiet(self):
        p=self.p
        p.fill('#expected','6000');p.fill('#paid','4500')
        p.click('#draft summary')
        self.assertNotIn('房租',p.inner_text('#message'))
        expect(p.locator('#message')).to_contain_text('4,500 元')
        p.check('#sign')
        expect(self.amount).to_contain_text('别把')
        expect(p.locator('#draft')).to_be_hidden()
        expect(p.locator('#message')).to_have_text('')
        expect(p.locator('#plan')).to_contain_text('1,500 元')
        self.shot('pay-sign')
        p.click('#hide')
        expect(p.locator('#page')).to_be_hidden()
        expect(p.locator('#paid')).to_have_value('')
        self.assertNotIn('4500',p.text_content('body'))

    def test_no_fictitious_deadlines_and_corrections(self):
        p=self.p
        p.fill('#expected','6000');p.fill('#paid','4500')
        p.click('#promise summary')
        p.fill('#offer','3000')
        expect(p.locator('#detail')).to_contain_text('超出')
        expect(p.locator('#draft')).to_be_hidden()
        p.fill('#offer','1000')
        self.assertNotIn('过期',p.inner_text('#result'))
        self.assertNotIn('天',p.inner_text('#result'))
        p.once('dialog',lambda dlg:dlg.dismiss())
        p.click('#none')
        expect(p.locator('#paid')).to_have_value('4500')
        p.fill('#expected','9999999999.99')
        for width in (320,390,768,1250):
            p.set_viewport_size(dict(width=width,height=750))
            self.assertTrue(p.evaluate('document.documentElement.scrollWidth<=window.innerWidth'))
        p.reload()
        expect(p.locator('#expected')).to_have_value('')
        expect(p.locator('#offer')).to_have_value('')

if __name__=='__main__':unittest.main(verbosity=2)
