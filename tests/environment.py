"""Synthetic personal events only. No live archive, services or accounts."""
import sys
import unittest
from datetime import date
from pathlib import Path

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"skills"/"shangban"/"scripts"))
from assess import TAGS, assess

TODAY=date(2026,12,21)

def event(i,*tags,case="A1",day=21,**extra):
    return dict(id=i,case=case,date=f"2026-12-{day:02d}",tags=list(tags),note="虚构",**extra)

def review(*events):
    return assess(events,TODAY)

def codes(*events):
    return [r["code"] for r in review(*events)]

class Environment(unittest.TestCase):
    def test_confirmed_tags_only(self):
        self.assertTrue({"环境隐患","已报隐患","单位称已改","无法安全核实","本人确认改善",
                         "隐患复发","现场险情","已脱离险情"}<=TAGS)
        e=event(1,"其他")
        e["note"]="模板中有现场险情、环境隐患、已报隐患"
        self.assertEqual(review(e),[])
        e=event(1,"环境隐患",evidence="客户消息：本人确认改善")
        self.assertEqual(codes(e),["workplace_hazard"])

    def test_safety_first_even_before_pay_or_deadline(self):
        danger=event(2,"现场险情","已脱离险情")
        facts=[event(1,"工资未付","收到文书"),danger,event(3,"单位称已改"),event(4,"本人确认改善")]
        self.assertEqual(review(*facts)[0]["code"],"workplace_danger")
        self.assertEqual(review(*facts)[0]["rank"],0)
        self.assertIn("不",review(*facts)[0]["action"])
        facts.append(event(5,"已脱离险情"))
        self.assertIn("workplace_claim",codes(*facts))
        self.assertNotIn("workplace_danger",codes(*facts))
        self.assertEqual(codes(*facts,event(6,"本人确认改善")),["document","wage"])

    def test_old_report_and_nonmatching_photo(self):
        old=event(1,"已报隐患")
        self.assertEqual(codes(old),["workplace_reported"])
        claims=[old,event(2,"单位称已改",evidence="白班停机照片")]
        self.assertEqual(codes(*claims),["workplace_claim"])
        result=review(*claims,event(3,"无法安全核实"),event(4,"单位称已改"))[0]
        self.assertEqual(result["code"],"workplace_unknown")
        self.assertIn("不返场",result["action"])
        self.assertEqual(result["ids"],[1,3,4])

    def test_cycle_dates_and_reopening(self):
        first=event(1,"环境隐患",day=18,check="2026-12-19")
        cleared=event(2,"本人确认改善",day=20)
        late=event(3,"已报隐患",day=19)
        self.assertEqual(review(cleared,late,first,event(4,"单位称已改")),[])
        for tag in ("环境隐患","隐患复发"):
            next_issue=review(cleared,first,late,event(5,tag))
            self.assertEqual([r["ids"] for r in next_issue],[[5]])
            self.assertEqual(next_issue[0]["code"],"workplace_hazard")
        self.assertEqual(codes(event(1,"环境隐患"),event(2,"本人确认改善",day=22)),["workplace_hazard"])
        self.assertEqual(codes(event(1,"隐患复发","本人确认改善","单位称已改")),["workplace_hazard"])

    def test_only_retire_matching_personal_reminders(self):
        check="2026-12-22"
        cases=[event(1,"已报隐患",check=check),event(2,"单位称已改","收到裁决",check=check),
               event(3,"已报隐患",case="B1",check=check),event(4,"本人确认改善")]
        result=review(*cases)
        self.assertEqual({r["code"] for r in result if r["case"]=="A1"},{"check2","deadline"})
        self.assertEqual({r["code"] for r in result if r["case"]=="B1"},{"check3","workplace_reported"})
        self.assertTrue(all("并非法定" in r["why"] for r in result if r["code"].startswith("check")))

    def test_correcting_either_side(self):
        records=[event(1,"环境隐患"),event(2,"本人确认改善")]
        self.assertEqual(review(*records),[])
        records.append(event(3,"无法安全核实",replaces=[2]))
        self.assertEqual(review(*records)[0]["ids"],[1,3])
        self.assertEqual(review(*records,event(4,"其他",replaces=[1,3])),[])

if __name__=="__main__":
    unittest.main(verbosity=2)
