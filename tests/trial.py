"""All fixtures are invented. No active archive, task or online account is used."""
import sys, tempfile, unittest, hashlib, json, re, subprocess, zipfile, math
from pathlib import Path
from datetime import datetime,timedelta
BASE=Path(__file__).resolve().parents[1]
S=BASE/"skills"/"shangban"
sys.path.insert(0,str(S/"scripts"))
from intake import classify,BJ
from vault import database,protect
from engine import run
from compare import compare

class Trial(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory(dir=Path.cwd())
        self.base=Path(self.temp.name)
        self.inbox=self.base/"inbox"
        self.inbox.mkdir()
        self.root=self.base/"archive"
        self.t=datetime(2026,12,18,7,59,58,tzinfo=BJ)
        self.go("setup",{"mode":"wide","roots":[str(self.inbox)]})
    def tearDown(self):self.temp.cleanup()
    def go(self,cmd,x=None):return run(cmd,x,self.root,self.t)
    def event(self,tags,d="2026-12-15",case="A1",**kw):
        return self.go("record",dict(tags=tags,date=d,case=case,note="虚构示范一",**kw))
    def codes(self):return {x["code"] for x in self.go("review")["risks"]}
    def test_replay(self):
        self.event(["代收转款"],"2026-12-16")
        self.assertNotIn("change",self.codes())
        self.event(["工资卡"])
        self.assertIn("change",self.codes())
        self.event(["已经转款","删记录"],"2026-12-17")
        self.assertTrue({"wipe","sent"}<=self.codes())
    def test_correction(self):
        a=self.event(["停班"])
        self.event(["个人辞职要求"],"2026-12-17")
        self.assertIn("forced",self.codes())
        self.event(["排班正常"],"2026-12-18",replaces=[a["id"]])
        self.assertNotIn("forced",self.codes())
        self.assertEqual(len(self.go("review")["events"]),3)
    def test_cases(self):
        self.event(["工资未付"])
        self.event(["宣称结清"],case="B1")
        self.assertNotIn("paid",self.codes())
        self.event(["宣称结清"],"2026-12-17")
        self.assertIn("paid",self.codes())
        with self.assertRaises(ValueError):self.event(["其他"],case="B1",replaces=[1])
    def test_clock(self):
        self.go("scan")
        self.assertEqual(self.go("latest")["period"],"2026-12-17")
        self.t+=timedelta(seconds=2)
        self.assertTrue(self.go("scan")["review"])
        self.assertFalse(self.go("scan")["review"])
        self.assertEqual(self.go("due")["period"],"2026-12-18")
        self.go("finish",dict(period="2026-12-18",strategy="已核对"))
        self.assertFalse(self.go("due")["due"])
        self.t+=timedelta(days=2,hours=3)
        self.assertTrue(self.go("scan")["review"])
        self.assertEqual(self.go("due")["period"],"2026-12-20")
    def test_leads(self):
        text="我被要求代收客户款再转给别人"
        target=self.inbox/"招聘工资.txt"
        target.write_text(text,encoding="utf8")
        (self.inbox/"无关内容.txt").write_text(text,encoding="utf8")
        (self.inbox/"招聘密码.txt").write_text(text,encoding="utf8")
        (self.inbox/"备份").mkdir()
        (self.inbox/"备份"/"离职.txt").write_text(text,encoding="utf8")
        self.assertEqual(self.go("scan")["scan"]["eligible"],1)
        self.assertEqual(self.go("scan")["new"],[])
        v=self.go("review")
        self.assertFalse(v["events"] or v["risks"])
        self.assertIn("代收转款",v["leads"][0]["tags"])
        self.assertNotIn("path",v["leads"][0])
        self.assertEqual(target.read_text(encoding="utf8"),text)
        self.go("resolve",["F1"])
        self.assertFalse(self.go("review")["leads"])
        target.write_text("明天不用来上班了",encoding="utf8")
        self.assertEqual(self.go("scan")["new"],[2])
        self.assertEqual(self.go("locate","F2")[0]["sha256"],hashlib.sha256(target.read_bytes()).hexdigest())
    def test_pause(self):
        self.go("pause")
        self.assertTrue(self.go("scan")["paused"])
        self.go("resume")
        self.assertIn("scan",self.go("scan"))
    def test_privacy(self):
        self.event(["放弃社保"])
        self.event(["放弃社保"])
        self.assertEqual(self.go("status")["events"],1)
        self.assertNotIn("虚构示范一".encode(),(self.root/"private.sqlite").read_bytes())
        b=protect(b"secret")
        with self.assertRaises(OSError):protect(b[:-4]+b"FAIL",True)
        with self.assertRaises(ValueError):self.event(["其他"],evidence="测试数字"+"0"*11)
    def test_status_without_install(self):
        blank=self.base/"another"
        self.assertEqual(run("status",root=blank),{"configured":False,"enabled":False})
        self.assertFalse(blank.exists())
    def test_scope(self):
        folder=dict(mode="folder",roots=[str(self.inbox)])
        self.assertFalse(self.go("scope",folder)["same"])
        self.go("setup",folder)
        self.assertTrue(self.go("scope",folder)["same"])
        with self.assertRaises(ValueError):self.go("setup",dict(mode="folder",roots=[str(self.inbox)]*2))
        with self.assertRaises(ValueError):self.go("setup",dict(mode="folder",roots=[str(self.inbox/"..")]))
        with self.assertRaises(ValueError):self.go("setup",dict(mode="chat",roots=[str(self.inbox)]))
        (self.inbox/"合同.txt").write_text("让我先签空白合同",encoding="utf8")
        self.go("scan")
        self.assertTrue(self.go("locate","F1"))
        self.event(["工资未付"])
        self.go("setup",dict(mode="chat"))
        self.assertFalse(self.go("review")["leads"])
        self.assertIsNone(self.go("latest"))
        self.assertFalse(self.go("locate","F1"))
        self.go("scan")
        self.assertFalse(self.go("due")["leads"])
        self.assertEqual(self.go("review")["active_ids"],[1])
        self.go("setup",folder)
        self.assertEqual(self.go("scan")["new"],[2])
        self.assertFalse(self.go("locate","F1"))
    def test_carry_over(self):
        self.event(["工资未付"])
        old=self.event(["工资未付"],evidence="截图待核")
        self.event(["工资未付"],evidence="银行记录已核",replaces=[old["id"]])
        self.event(["宣称结清"])
        self.assertEqual(self.go("review")["active_ids"],[1,3,4])
        self.assertIn("paid",self.codes())
        self.assertEqual(compare(dict(due=6800,paid=2000+800+600,offer=0,options=[]))["尚未支付"],3400)
    def test_negatives(self):
        for a in ["无需交押金","客户让我们收货后再转运","正常发放本人工资","不需要你刷流水","反诈提醒不要替人代收货款","报销凭本人发票办理"]:
            self.assertFalse(set(classify(a)) - {"工资卡"},(a,classify(a)))
        self.assertNotIn("代收转款",classify("人事让我提交工资卡号用于发本人工资"))
        self.assertIn("要求付款",classify("当初说不收押金，现在却让我交押金"))
        self.assertIn("空白签字",classify("让我先签空白合同"))
        self.assertIn("收到裁决",classify("收到劳动仲裁裁决书"))
    def test_files(self):
        with zipfile.ZipFile(self.inbox/"劳动合同.docx","w") as z:
            z.writestr("word/document.xml",'<w:p xmlns:w="urn:w"><w:t>让我先签</w:t><w:t>空白合同</w:t></w:p>')
        (self.inbox/"劳动仲裁.png").write_bytes(b"fake")
        self.go("scan")
        leads=self.go("review")["leads"]
        self.assertTrue(any("空白签字" in f["tags"] for f in leads))
        self.assertTrue(any("待看" in f["coverage"] for f in leads))
    def test_math(self):
        opt=dict(name="演算",low=0,high=6000,fee=50,hours=5,rate=30,days=30,daily=0)
        x=dict(due=6000,paid=0,offer=4500,options=[opt],benchmark=4500)
        r=compare(x)
        self.assertEqual(r["尚未支付"],6000)
        self.assertEqual(r["若新承诺足额到账后尚差"],1500)
        self.assertEqual(r["方案"][0]["两种结果下追平参照所需较好结果概率"],.78333)
        self.assertNotIn("假设下期望净额",r["方案"][0])
        opt.update(p=.8,basis="假设")
        x.update(buffer=3000,paid=2000,offer=0)
        y=compare(x)
        self.assertEqual(y["尚未支付"],4000)
        self.assertLess(y["方案"][0]["对数效用等价净额"],y["方案"][0]["假设下期望净额"])
    def test_links(self):
        for p in S.rglob("*.md"):
            for url in re.findall(r"\]\(([^)]+)\)",p.read_text(encoding="utf-8-sig")):
                if not url.startswith("https://"):self.assertTrue((p.parent/url).is_file(),url)

if __name__=="__main__":unittest.main(verbosity=2)
