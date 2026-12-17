"""Offline smoke tests. Only temporary files are read or written."""

from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

SCRIPT = Path(__file__).resolve().parents[1] / "scripts/check_ai_rules.py"
OLD = r"""DOMAIN-KEYWORD,openai
DOMAIN-KEYWORD,alkalimakersuite-pa.clients6.google.com
URL-REGEX,https://www\.google\.com/.*continue=https://gemini\.google\.com.+"""
CUSTOM = r"""DOMAIN-SUFFIX,openai.com
DOMAIN-SUFFIX,openai.azure.com
DOMAIN,cdn.openaimerge.com
DOMAIN,alkalimakersuite-pa.clients6.google.com
URL-REGEX,^https://www\.google\.com/.*[?&]continue=https(://|%3[Aa]%2[Ff]%2[Ff])gemini\.google\.com(/|%2[Ff]|$)"""


class Checker(unittest.TestCase):
    def check(self, upstream, local="DOMAIN-SUFFIX,example.org", expected=0, strict=True, apply=False):
        with tempfile.TemporaryDirectory() as temp:
            here = Path(temp)
            args = [sys.executable, str(SCRIPT), "--upstream", "up", "--local", "local"]
            if strict:
                args.append("--fail-on-change")
            if apply:
                args += ["--apply-candidates", "--github-output", "out"]
                (here / "out").write_text("existing=1\n", encoding="utf-8")
            (here / "up").write_text(upstream, encoding="utf-8")
            (here / "local").write_text(local, encoding="utf-8")
            result = subprocess.run(args + ["--report", "summary"], cwd=temp,
                                    text=True, capture_output=True)
            summary = (here / "summary").read_text(encoding="utf-8")
            self.assertEqual(result.returncode, expected, summary + result.stderr)
            self.assertEqual((here / "up").read_text(encoding="utf-8"), upstream)
            updated = (here / "local").read_text(encoding="utf-8")
            if apply and expected == 0:
                return updated, (here / "out").read_text(encoding="utf-8"), summary
            self.assertEqual(updated, local)
            self.assertEqual(result.stdout, "")
            return summary

    def test_domain_boundaries_and_deduplication(self):
        text = self.check("""# Ignore this
DOMAIN,7h15.rul353t.1s.m4d3.by.sukk4w.skk.moe
DOMAIN,store.example.org
DOMAIN-SUFFIX,child.example.org
DOMAIN,notexample.org
DOMAIN,NOTEXAMPLE.ORG
DOMAIN-SUFFIX,fresh.org
DOMAIN-SUFFIX,child.fresh.org
DOMAIN,store.fresh.org""", expected=1)
        self.assertIn("共 2 条", text)
        self.assertEqual(text.count("DOMAIN,notexample.org"), 1)
        self.assertIn("DOMAIN-SUFFIX,fresh.org", text)
        self.assertNotIn("store.", text)

    def test_exact_rule_cannot_cover_subdomains(self):
        self.check("DOMAIN-SUFFIX,example.org", "DOMAIN,example.org", expected=1)
        self.check("DOMAIN,us-aiplatform.googleapis.com",
                   "DOMAIN-WILDCARD,*-aiplatform.googleapis.com")

    def test_only_known_differences_are_suppressed(self):
        self.assertIn("共 0 条", self.check(OLD, CUSTOM))
        self.assertIn("共 3 条", self.check(OLD, expected=1))
        changed = OLD.replace("openai", "another").replace("gemini", "new")
        self.assertIn("共 2 条", self.check(changed, CUSTOM, expected=1))

    def test_candidates_are_escaped_and_optional(self):
        text = self.check("URL-REGEX,</pre><img>```##[error]", strict=False)
        for unsafe in ("<img>", "```", "##[error]"):
            self.assertNotIn(unsafe, text)
        self.assertIn("&lt;img&gt;", text)

    def test_malformed_inputs_fail(self):
        for line in ("", "# empty", "<html>", "DOMAIN,bad..host",
                     "DOMAIN,a.org,DIRECT", "RULE-SET,x", "URL-REGEX,("):
            with self.subTest(line=line):
                self.check(line, expected=2)

    def test_local_route_boundaries(self):
        for rule in ("DOMAIN-SUFFIX,google.com", "DOMAIN-WILDCARD,*.github.com",
                     "DOMAIN-SUFFIX,deepseek.com", "DOMAIN,api.kimi.com",
                     "DOMAIN-KEYWORD,qwen", "URL-REGEX,^https://.*"):
            with self.subTest(rule=rule):
                self.check("DOMAIN,ok.org", rule, expected=2)
        self.check("DOMAIN,api.github.com", "DOMAIN,api.github.com")


    def test_pull_request_additions_are_narrow_and_repeatable(self):
        local = "DOMAIN,local-only.org"
        up = """# untrusted comment
DOMAIN-SUFFIX,google.com
DOMAIN-SUFFIX,gemini.google.com
DOMAIN,example.gemini.google.com
DOMAIN,new.example.org
DOMAIN,NEW.EXAMPLE.ORG
DOMAIN-KEYWORD,search
DOMAIN-WILDCARD,*.all.org
URL-REGEX,</pre><img>##[warning]
"""
        patched, output, report = self.check(up, local, apply=True, strict=False)
        self.assertEqual(patched, local + "\n\n# 上游新增的 AI 服务域名\n"
                         "DOMAIN,new.example.org\nDOMAIN-SUFFIX,gemini.google.com\n")
        self.assertEqual(output, "existing=1\ncandidate_count=6\nadded_count=2\nmanual_count=4\n")
        self.assertIn("DOMAIN-KEYWORD,search", report)
        self.assertNotIn("<img>", report)
        again, counts, _ = self.check(up, patched, apply=True, strict=False)
        self.assertEqual(patched, again)
        self.assertIn("added_count=0\n", counts)
        later, _, _ = self.check("DOMAIN,later.org", patched, apply=True, strict=False)
        self.assertEqual(later, patched + "DOMAIN,later.org\n")

    def test_domestic_and_shared_routes_never_added(self):
        hosts = """
chat.deepseek.com api.deepseek.com www.doubao.com chat.qwen.ai qwen.ai qianwen.com
tongyi.aliyun.com dashscope.aliyuncs.com kimi.com api.moonshot.cn kimi.moonshot.cn
moonshot.ai chatglm.cn bigmodel.cn z.ai minimaxi.com minimax.io minimax.chat
yuanbao.tencent.com hunyuan.tencent.com yiyan.baidu.com wenxin.baidu.com spark.xfyun.cn
www.coze.cn www.zhipuai.cn open.bigmodel.cn api.siliconflow.cn seed.bytedance.com
ark.cn-beijing.volces.com www.modelscope.cn www.kimi.ai klingai.kuaishou.com
jimeng.jianying.com www.liblib.art hailuoai.com www.trae.cn
com io co.uk com.au cn google.com googleapis.com github.com accounts.google.com
googleusercontent.com raw.githubusercontent.com microsoft.com amazonaws.com
""".split()
        up = "\n".join(f"{k},{h}" for h in hosts for k in ("DOMAIN", "DOMAIN-SUFFIX"))
        original = "DOMAIN,ok.org"
        result, counts, _ = self.check(up, original, apply=True, strict=False)
        self.assertEqual(result, original)
        self.assertIn(f"manual_count={len(hosts) * 2}\n", counts)

    def test_no_partial_output_after_invalid_input(self):
        self.check("DOMAIN,ok.org\nDOMAIN,added.org,REJECT", apply=True, expected=2)


if __name__ == "__main__":
    unittest.main()
