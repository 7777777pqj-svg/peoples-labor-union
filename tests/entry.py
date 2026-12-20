"""Verify the one-copy prompt and all local entry points without network access."""
from html import escape, unescape
from pathlib import Path
import argparse
import re
import unittest

BASE = Path(__file__).resolve().parents[1]
PHONE = BASE / "docs" / "index.html"
README = BASE / "README.md"
CHAT = (BASE / "CHAT.txt").read_text("utf-8").strip()
RAW = "https://raw.githubusercontent.com/7777777pqj-svg/peoples-labor-union/main/"
MOBILE = "https://7777777pqj-svg.github.io/peoples-labor-union/"
AREA = r'(<textarea id="prompt"[^>]*>)(.*?)(</textarea>)'
BLOCK = r'(^\x60{3}text\n)(.*?)(\n\x60{3}$)'

def sync():
    for file, regex, content in [(PHONE, AREA, escape(CHAT)), (README, BLOCK, CHAT)]:
        old = file.read_text("utf-8")
        new, count = re.subn(regex, lambda m:m[1] + content + m[3], old, flags=re.S|re.M)
        if count != 1:
            raise ValueError(f"Expected one prompt in {file.name}")
        if old != new:
            file.write_text(new, encoding="utf8", newline="\n")

class Entry(unittest.TestCase):
    def test_same_prompt(self):
        self.assertEqual(unescape(re.search(AREA, PHONE.read_text("utf-8"), re.S)[2]), CHAT)
        self.assertEqual(re.search(BLOCK, README.read_text("utf-8"), re.M|re.S)[2], CHAT)
        self.assertIn(MOBILE, README.read_text("utf-8"))
        self.assertEqual(re.findall(r'https?://\S+', CHAT), [RAW+"START.md"])
        self.assertNotIn("__PROMPT__", PHONE.read_text("utf-8"))
    def test_targets(self):
        docs = [*BASE.glob("*.md"), *BASE.glob("skills/**/*.md"), PHONE]
        for file in docs:
            text = file.read_text("utf-8-sig")
            for link in re.findall(r'\]\(([^)]+)\)|href="([^"]+)"', text):
                url = next(x for x in link if x)
                if url.startswith(RAW):
                    target = BASE / url.removeprefix(RAW)
                elif url.startswith(("https://","data:","#")):
                    continue
                else:
                    target = file.parent / url
                self.assertTrue(target.resolve().is_relative_to(BASE) and target.is_file(),url)
    def test_page(self):
        html = PHONE.read_text("utf-8")
        self.assertNotRegex(html,r'<(?:form|input|iframe)\b|<script[^>]*\bsrc=|clipboard\.read|fetch\(|sendBeacon|XMLHttpRequest|localStorage|sessionStorage')
        self.assertIn("navigator.clipboard.writeText(promptText.value)",html)
        self.assertIn("promptText.select()", html)
        self.assertRegex(html,r'<textarea id="prompt" readonly')
    def test_drop_in(self):
        self.assertLess(len(CHAT),360)
        for phrase in ("实际到账","关键原话","打不开","同意"):
            self.assertIn(phrase, CHAT)
        bot = (BASE / "BOT.md").read_text("utf-8")
        self.assertNotRegex(bot, r"https?://|__PROMPT__")
        self.assertIn("实收", bot)
        self.assertIn("隔离", bot)
        self.assertIn("active_ids",(BASE/"skills/shangban/references/follow.md").read_text("utf-8"))

if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--sync", action="store_true")
    if parser.parse_args().sync:
        sync()
    unittest.main(argv=["entry"], verbosity=2)
