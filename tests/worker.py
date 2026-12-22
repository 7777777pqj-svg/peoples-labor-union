"""Exercise the personal page offline. Set BROWSER_CHANNEL if needed."""
import os,unittest
from pathlib import Path
from playwright.sync_api import sync_playwright

DOCS=Path(__file__).resolve().parents[1]/'docs'
class Worker(unittest.TestCase):
    def test_actions(self):
        with sync_playwright() as pw:
            b=pw.chromium.launch(channel=os.environ.get('BROWSER_CHANNEL','msedge'),headless=True,args=['--disable-sync','--disable-background-networking'])
            ctx=b.new_context(offline=True,locale='zh-CN')
            page=ctx.new_page()
            page.set_default_timeout(3500)
            page.set_default_navigation_timeout(30000)
            errs=[];net=[]
            page.on('pageerror',lambda e:errs.append(str(e)))
            page.on('request',lambda r:net.append(r.url) if r.url.startswith('http') else None)
            def shot(name):
                if os.environ.get('PLU_SCREENSHOTS'):
                    page.screenshot(path=str(Path(os.environ['PLU_SCREENSHOTS'])/(name+'.png')),full_page=True)
            def fits():
                self.assertTrue(page.evaluate("document.documentElement.scrollWidth<=window.innerWidth"))
            page.set_viewport_size(dict(width=375,height=812))
            page.goto((DOCS/'index.html').as_uri());fits()
            shot('entry')
            page.click('a[href="follow.html"]')
            fits();shot('first')
            self.assertTrue(page.is_visible('#help'))
            page.click('#danger')
            self.assertFalse(page.is_visible('#work'))
            self.assertIn('先到安全',page.inner_text('#urgent'))
            self.assertIn('119',page.inner_text('#urgent'))
            page.click('#back');page.click('#safe')
            page.select_option('#issue','exposure')
            page.select_option('#phase','claimed')
            self.assertIn('效果待核',page.inner_text('#plan'))
            self.assertFalse(page.is_visible('#drafts'))
            shot('worker')
            for width in (320,390,768,1250):
                page.set_viewport_size(dict(width=width,height=800));fits()
            page.uncheck('#risk')
            self.assertTrue(page.is_visible('#drafts'))
            page.click('#drafts summary:first-child',strict=False)
            self.assertIn('方便',page.inner_text('#short'))
            page.check('#due')
            self.assertFalse(page.is_visible('#drafts'));self.assertTrue(page.is_visible('#limits'))
            page.uncheck('#due')
            page.select_option('#phase','unknown')
            self.assertFalse(page.is_visible('#drafts'))
            page.click('#remember')
            page.click('#history > summary');page.click('#pause')
            self.assertTrue(page.is_disabled('#remember'))
            self.assertTrue(page.is_visible('#help'))
            page.click('#pause');page.select_option('#phase','improved');page.click('#remember')
            self.assertIn('本人见到改善',page.inner_text('#path'))
            page.select_option('#phase','again');page.click('#remember')
            self.assertIn('重新跟进',page.inner_text('#path'))
            page.click('#dangerAgain')
            self.assertFalse(page.is_visible('#history'))
            page.click('#back');page.click('#safe')
            self.assertTrue(page.is_checked('#risk'))
            self.assertEqual(page.locator('#log li').count(),3)
            page.click('#hideNow')
            self.assertEqual(page.locator('#log li').count(),0)
            self.assertEqual(page.inner_text('body').strip().splitlines()[0],'先停在这里。')
            self.assertEqual(errs,[]);self.assertEqual(net,[])
            b.close()
if __name__=='__main__':unittest.main(verbosity=2)
