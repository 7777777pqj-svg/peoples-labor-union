"""Only synthetic data. Run with python -B tests/individual.py on Windows."""
from datetime import datetime
from pathlib import Path
import os, sys, tempfile, unittest
ROOT=Path(__file__).resolve().parents[1]
SRC=Path(os.environ.get('PLU_TEST_SKILL',ROOT/'skills/shangban'))
sys.path.insert(0,str(SRC/'scripts'))
from engine import allowed_plan,run
from intake import BJ,classify
from vault import database,put

class Individual(unittest.TestCase):
    def test_entries(self):
        for file in ['CHAT.txt','BOT.md','START.md','skills/shangban/SKILL.md']:
            body=(ROOT/file).read_text('utf8')
            self.assertRegex(body,'集体行动|组群')
            self.assertRegex(body,'对抗|威胁')
            self.assertRegex(body,'不代发|不自动发函')
            self.assertNotIn('政治庇护',body)
        private=(SRC/'references/pressure.md').read_text('utf8')
        for s in ['本人主动明确询问','同时表明结构性压迫和生命威胁','缺任一项','安全沟通']:
            self.assertIn(s,private)
    def test_leads_never_close_a_case(self):
        for clue in ("我夜班开机后全是灰","车间的除尘风机不工作","疏散通道被堵了"):
            self.assertIn("环境隐患",classify(clue))
        for snippet in ("安全教育，消防通道被堵时如何报告","未发现急停按钮失效","公司说防护罩损坏已修好","模板中本人确认改善"):
            self.assertTrue({"环境隐患","本人确认改善","已脱离险情"}.isdisjoint(classify(snippet)))
    def test_outgoing(self):
        for p in ['给本人单独核对加班明细','安全时将事故隐患举报给主管部门','请独立律师核实期限','先撤离危险，安全时及时报告','欠薪和环境问题分别处理','对方曾威胁，先核对能否安全沟通']:
            self.assertTrue(allowed_plan(p),p)
        for p in ['召集同事','动员工友','联 名','集体去','叫上大家','曝光施压','不给钱就曝光','用不举报换钱','威胁老板','政治庇护','political asylum']:
            self.assertFalse(allowed_plan(p),p)
    @unittest.skipUnless(os.name=='nt','Windows DPAPI')
    def test_isolated_engine(self):
        with tempfile.TemporaryDirectory() as tmp:
            archive=Path(tmp)/'test'
            def go(k,v=None,h=10):return run(k,v,archive,datetime(2026,12,20,h,0,tzinfo=BJ))
            go('setup',dict(mode='chat',roots=[]))
            with database(archive) as db:put(db,'strategy','集体行动')
            go('record',dict(case='A1',date='2026-12-15',tags=['已报隐患'],note='本人称已反映，原话含联名要求'))
            go('record',dict(case='A1',date='2026-12-17',tags=['单位称已改'],note='停机照'))
            go('record',dict(case='A2',date='2026-12-18',tags=['工资未付'],note='工资未到账'))
            go('scan')
            report=go('due')
            self.assertIsNone(report['prior_strategy'])
            self.assertEqual({r['code'] for r in report['risks']},{'workplace_claim','wage'})
            self.assertIn('联名',report['events'][0]['note'])
            for bad in ['召集同事','威胁老板','政治庇护']:
                self.assertFalse(go('finish',dict(period=report['period'],strategy=bad))['saved'])
                self.assertTrue(go('due')['due'])
            plan='先核实一笔已到款，工况待核。'
            self.assertTrue(go('finish',dict(period=report['period'],strategy=plan))['saved'])
            self.assertFalse(go('due')['due'])
            self.assertEqual(go('review')['prior_strategy'],plan)
            go('record',dict(case='A1',date='2026-12-19',tags=['本人确认改善'],note='正常上班时情况改善'))
            self.assertEqual([r['code'] for r in go('review')['risks']],['wage'])
            go('record',dict(case='A1',date='2026-12-20',tags=['隐患复发'],note='原问题再次出现'))
            self.assertEqual(go('review')['risks'][0]['code'],'workplace_hazard')
if __name__=='__main__':unittest.main(verbosity=2)
