"""Behavioral safeguards. Synthetic events only, with a temporary local vault on Windows."""
from datetime import date, datetime
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(Path(os.getenv("PLU_TEST_SKILL", ROOT / "skills/shangban")) / "scripts"))
from assess import assess

TODAY = date(2026, 12, 21)
PRIVATE = "房租明天到期，不能让对方知道"


def event(i, *tags, day=21, case="A1", **fields):
    return dict(id=i, tags=list(tags), date=f"2026-12-{day:02}", case=case, note=PRIVATE, **fields)


def review(*events):
    return assess(events, TODAY)


class NextStep(unittest.TestCase):
    def test_one_step_per_case_and_no_guessed_loss(self):
        hours = event(1, "加班安排", evidence="仅有打卡图")
        self.assertEqual(review(event(9, "其他", evidence="加班安排 考勤将失效")), [])
        single = review(hours)[0]["guidance"]
        self.assertIn("待核", single["progress"])
        self.assertIsNone(single["waiting_cost"])
        self.assertIn("如果只有打卡", single["if_then"])
        risks = review(hours, event(2, "考勤将失效"), event(3, "工资未付", case="B1"))
        self.assertEqual([r["code"] for r in risks if "guidance" in r], ["accessloss", "wage"])
        self.assertIn("可能", risks[0]["guidance"]["waiting_cost"])
        self.assertIn("不绕过权限", risks[0]["guidance"]["if_then"])
        rendered = json.dumps(risks, ensure_ascii=False)
        self.assertNotRegex(rendered, "房租|仅有打卡图|元|胜率|还剩|自动提交")

    def test_correction_withdraws_old_advice(self):
        cases = [event(1, "工资未付", day=18), event(2, "宣称结清", day=19)]
        paid = review(*cases)[0]
        self.assertEqual(paid["code"], "paid")
        self.assertIn("先别确认", paid["action"])
        self.assertIn("先签", paid["guidance"]["if_then"])
        corrected = review(*cases, event(3, "延后支付", replaces=[2]))
        self.assertEqual(corrected[0]["code"], "delay")
        self.assertIn("约定日", corrected[0]["guidance"]["if_then"])
        self.assertNotIn(2, [i for item in corrected for i in item["ids"]])

    def test_self_check_never_sets_a_legal_deadline(self):
        personal = event(1, "其他", check="2026-12-22")
        check = review(personal)[0]
        self.assertIn("并非法定", check["why"])
        self.assertIsNone(check["guidance"]["waiting_cost"])
        self.assertEqual(review(event(2, "收到文书", day=22)), [])
        result = review(personal, event(3, "收到文书"))
        self.assertEqual([r["code"] for r in result], ["document", "check1"])
        self.assertIn("如果", result[0]["guidance"]["waiting_cost"])
        self.assertNotIn("2026-12-22", str(result[0]))

    def test_recurrence_survives_claims_in_either_order(self):
        again = event(1, "隐患复发", day=19)
        for day in (18, 19, 20):
            claim = event(2, "单位称已改", day=day)
            item = review(again, claim)[0]
            self.assertEqual((item["code"], item["rank"]), ("workplace_hazard", 1))
            self.assertIn("再次出现", item["guidance"]["progress"])
            self.assertIn("避险", item["action"])
            reported = event(3, "已报隐患", day=19)
            item = review(reported, claim, again)[0]
            self.assertIn("已反映复发", item["guidance"]["progress"])
            self.assertIn("不返场", item["action"])
            self.assertEqual(review(reported, claim, again, event(4, "本人确认改善")), [])
        unsafe = review(again, event(2, "无法安全核实"), event(3, "单位称已改"))[0]
        self.assertEqual(unsafe["code"], "workplace_unknown")
        self.assertIn("复发", unsafe["guidance"]["progress"])

    def test_immediate_danger_preempts_prompts(self):
        records = [event(1, "隐患复发", "工资未付"), event(2, "现场险情"),
                   event(3, "单位称已改"), event(4, "本人确认改善")]
        risks = review(*records)
        self.assertEqual(risks[0]["rank"], 0)
        self.assertFalse(any("guidance" in r for r in risks))
        self.assertIn("避险", review(*records, event(5, "已脱离险情"))[0]["action"])
        self.assertFalse(any("guidance" in r for r in review(event(1, "人身危险", "收到文书"))))

    @unittest.skipUnless(os.name == "nt", "Windows DPAPI")
    def test_local_review_keeps_guidance_private_and_stable(self):
        from intake import BJ
        from engine import run
        with tempfile.TemporaryDirectory() as folder:
            def call(name, data=None):
                return run(name, data, Path(folder) / "archive", datetime(2026, 12, 21, 9, tzinfo=BJ))
            call("setup", dict(mode="chat", roots=[]))
            item = event(1, "加班安排")
            del item["id"]
            first = call("record", item)["risks"]
            self.assertIn("guidance", first[0])
            call("scan")
            self.assertEqual(call("due")["risks"], first)
            self.assertEqual(call("latest")["risks"], first)
            self.assertNotIn("guidance", str(call("status")))
            self.assertNotIn(PRIVATE, str(call("latest")))
            call("finish", dict(period=TODAY.isoformat(), strategy="先核对当天工作安排。"))
            self.assertEqual(call("review")["added"], [])
            self.assertEqual(call("review")["removed"], [])


if __name__ == "__main__":
    unittest.main(verbosity=2)
