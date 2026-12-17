#!/usr/bin/env python3
"""Check a local Sukka snapshot. Optionally append narrow candidates to a PR working copy."""

import argparse
from fnmatch import fnmatchcase
from html import escape
from pathlib import Path
import re
import sys

LOCAL = Path(__file__).resolve().parents[1] / "surge/conf/ai.conf"
MARKER = ("DOMAIN", "7h15.rul353t.1s.m4d3.by.sukk4w.skk.moe")
MAKERSUITE = "alkalimakersuite-pa.clients6.google.com"
REDIRECT = r"https://www\.google\.com/.*continue=https://gemini\.google\.com.+"
STRICT_REDIRECT = r"^https://www\.google\.com/.*[?&]continue=https(://|%3[Aa]%2[Ff]%2[Ff])gemini\.google\.com(/|%2[Ff]|$)"
# An exception applies only if both the upstream rule and our narrower replacement still exist.
EXCEPTIONS = {
    ("DOMAIN-KEYWORD", "openai"): (
        {("DOMAIN-SUFFIX", "openai.com"), ("DOMAIN-SUFFIX", "openai.azure.com"),
         ("DOMAIN", "cdn.openaimerge.com")},
        "OpenAI 仅匹配已确认的域名，避免按 openai 字符串分流。",
    ),
    ("DOMAIN-KEYWORD", MAKERSUITE): (
        {("DOMAIN", MAKERSUITE)}, "MakerSuite 接口仅匹配完整主机名。",
    ),
    ("URL-REGEX", REDIRECT): (
        {("URL-REGEX", STRICT_REDIRECT)}, "Gemini 跳转仅匹配指定的参数和目标域名边界。",
    ),
}
DOMESTIC = """
deepseek.com doubao.com qwen.ai qianwen.com tongyi.aliyun.com dashscope.aliyuncs.com
kimi.com moonshot.cn moonshot.ai chatglm.cn bigmodel.cn z.ai minimaxi.com minimax.io
minimax.chat yuanbao.tencent.com hunyuan.tencent.com yiyan.baidu.com wenxin.baidu.com
spark.xfyun.cn coze.cn zhipuai.cn siliconflow.cn seed.bytedance.com ark.cn-beijing.volces.com
modelscope.cn kimi.ai klingai.kuaishou.com jimeng.jianying.com liblib.art hailuoai.com trae.cn
""".split()
SHARED = """
google.com googleapis.com googleusercontent.com google.dev gstatic.com github.com
githubusercontent.com github.io microsoft.com bing.com amazonaws.com azure.com apple.com
cloudflare.com cloudfront.net vercel.app vercel.sh workers.dev pages.dev appspot.com run.app
githubassets.com googlevideo.com gmail.com youtube.com s3.amazonaws.com api.aws
azurefd.net webpubsub.azure.com microsoftonline.com live.com storage.cloud.google.com
baidu.com tencent.com qq.com aliyun.com aliyuncs.com bytedance.com volces.com
""".split()
PROBES = {s + host for host in DOMESTIC + SHARED for s in ("", "www.")}
PROBES.update("""
chat.deepseek.com api.deepseek.com chat.qwen.ai api.moonshot.cn kimi.moonshot.cn
open.bigmodel.cn api.siliconflow.cn accounts.google.com mail.google.com drive.google.com
storage.googleapis.com raw.githubusercontent.com
""".split())
HEADER = "# 上游新增的 AI 服务域名"


class InvalidRules(ValueError):
    pass


def read_rules(path, source):
    with path.open("rb") as file:
        data = file.read(1024 * 1024 + 1)
    if len(data) > 1024 * 1024:
        raise InvalidRules(f"{source}文件过大")
    result = set()
    for n, raw in enumerate(data.decode("utf-8-sig").splitlines(), 1):
        line = raw.strip()
        if not line or line.startswith(("#", ";", "//")):
            continue
        kind, _, value = line.partition(",")
        kind, value = kind.strip().upper(), value.strip()
        valid = 0 < len(value) <= 1024 and value.isascii() and value.isprintable()
        if kind == "URL-REGEX" and valid:
            try:
                re.compile(value)  # Syntax only. Never match an upstream regular expression.
            except (re.error, OverflowError, RecursionError):
                valid = False
        elif kind == "DOMAIN-KEYWORD":
            value = value.lower()
            valid = valid and re.fullmatch(r"[a-z0-9_.-]+", value)
        elif kind in ("DOMAIN", "DOMAIN-SUFFIX", "DOMAIN-WILDCARD"):
            value = value.lower()
            name = value.replace("*", "x").replace("?", "x") if kind == "DOMAIN-WILDCARD" else value
            valid = valid and len(name) <= 253 and all(
                re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?", part)
                for part in name.split(".")
            )
        else:
            valid = False
        if not valid:
            raise InvalidRules(f"{source}第 {n} 行格式错误或包含未支持的规则类型")
        if (kind, value) != MARKER:
            result.add((kind, value))
    if not result:
        raise InvalidRules(f"{source}没有可检查的规则")
    return result


def suffix_covers(rules, kind, value):
    if kind not in ("DOMAIN", "DOMAIN-SUFFIX", "DOMAIN-WILDCARD"):
        return False
    labels = value.split(".")
    start = 1 if kind == "DOMAIN-SUFFIX" else 0  # Skip the rule itself when deduplicating.
    return any(("DOMAIN-SUFFIX", ".".join(labels[i:])) in rules for i in range(start, len(labels)))


def covers(rules, kind, value):
    if (kind, value) in rules or suffix_covers(rules, kind, value):
        return True
    return kind == "DOMAIN" and any(
        (k == "DOMAIN-WILDCARD" and fnmatchcase(value, v)) or
        (k == "DOMAIN-KEYWORD" and v in value) for k, v in rules
    )


def safe_domain(kind, host):
    if kind not in ("DOMAIN", "DOMAIN-SUFFIX"):
        return False
    labels = host.split(".")
    if len(labels) < 2 or not re.fullmatch("[a-z]{2,63}", labels[-1]):
        return False
    # Block common country registries and shared infrastructure. This is not a public suffix list.
    if labels[-1] in ("cn", "local", "localhost", "internal", "invalid", "arpa", "onion"):
        return False
    if len(labels) == 2 and len(labels[-1]) == 2 and labels[0] in (
        "ac", "co", "com", "edu", "gov", "mil", "net", "org", "ne", "or", "go", "sch"
    ):
        return False
    if host in PROBES or any(host.endswith("." + d) for d in DOMESTIC):
        return False
    return kind != "DOMAIN-SUFFIX" or not any(h.endswith("." + host) for h in PROBES)


def validate_local(local):
    for host in sorted(PROBES):
        if covers(local, "DOMAIN", host) or any(
            k == "URL-REGEX" and re.search(v, f"https://{host}/") for k, v in local
        ):
            raise InvalidRules(f"本地 AI 规则误匹配受保护的域名 {host}")
    for kind, value in local:
        if kind in ("DOMAIN", "DOMAIN-SUFFIX") and not safe_domain(kind, value):
            raise InvalidRules("本地 AI 域名属于国内服务、共享基础设施或匹配范围过宽")
        if kind == "DOMAIN-WILDCARD" and any(value.endswith("." + h) for h in DOMESTIC):
            raise InvalidRules("本地 AI 通配规则包含国内 AI 的子域名")


def compare(local, upstream):
    validate_local(local)
    missing = {r for r in upstream if not covers(local, *r)}
    notes = []
    for rule, (replacement, reason) in EXCEPTIONS.items():
        if rule in missing and replacement <= local:
            missing.remove(rule)
            notes.append(reason)
    # A blocked parent must not hide a valid child such as gemini.google.com.
    allowed = {r for r in missing if safe_domain(*r)}
    additions = sorted(r for r in allowed if not suffix_covers(allowed, *r))
    return additions, sorted(missing - allowed), notes


def append_candidates(path, additions):
    current = path.read_text(encoding="utf-8")
    title = "" if HEADER in current.splitlines() else HEADER + "\n"
    with path.open("a", encoding="utf-8") as out:
        if not current.endswith("\n"):
            out.write("\n")
        if title:
            out.write("\n" + title)
        for kind, host in additions:
            out.write(f"{kind},{host}\n")


def summary(local, upstream, additions, manual, notes, added):
    lines = [f"本地 {len(local)} 条，上游 {len(upstream)} 条（已去重并忽略署名标记）。",
             f"待核对的候选规则共 {len(additions) + len(manual)} 条。工作副本新增 {added} 条。"]
    for title, rules in (("域名候选", additions), ("仅供人工核对，未写入工作副本", manual)):
        if rules:
            body = "\n".join(k + "," + v for k, v in rules)
            safe = escape(body).replace("#", "&#35;").replace("`", "&#96;")
            lines += ["", f"### {title}（{len(rules)} 条）", "", f"<pre>{safe}</pre>"]
    if notes:
        lines += ["", "以下差异已按预设范围处理。", ""] + ["- " + note for note in notes]
    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--local", type=Path, default=LOCAL)
    parser.add_argument("--upstream", type=Path, required=True)
    parser.add_argument("--report", type=Path, help="Write a Markdown summary instead of stdout")
    parser.add_argument("--fail-on-change", action="store_true", help="Exit 1 on new candidates")
    parser.add_argument("--apply-candidates", action="store_true", help="Append eligible domains to the PR working copy")
    parser.add_argument("--github-output", type=Path, help="Append numeric counts to GITHUB_OUTPUT")
    args = parser.parse_args()
    paths = [p for p in (args.local, args.upstream, args.github_output, args.report) if p]
    for i, path in enumerate(paths):
        if any(path.resolve() == other.resolve() or
               (path.exists() and other.exists() and path.samefile(other)) for other in paths[:i]):
            parser.error("输入和输出文件必须各不相同")
    try:
        local = read_rules(args.local, "本地")
        upstream = read_rules(args.upstream, "上游")
        additions, manual, notes = compare(local, upstream)
        added = len(additions) if args.apply_candidates else 0
        if added:
            validate_local(local.union(additions))
            if args.local.is_symlink():
                raise InvalidRules("无法将候选写入符号链接")
            append_candidates(args.local, additions)
        body = summary(local, upstream, additions, manual, notes, added)
        total = len(additions) + len(manual)
        if args.github_output:
            with args.github_output.open("a", encoding="utf-8") as out:
                out.write(f"candidate_count={total}\nadded_count={added}\nmanual_count={len(manual)}\n")
        status = int(bool(total) and args.fail_on_change)
    except InvalidRules as err:
        body, status = str(err), 2
    except (UnicodeError, OSError):
        body, status = "无法读写文件，请检查路径、权限和 UTF-8 编码。", 2
    report = "## Surge AI 规则检查\n\n" + body + "\n"
    if args.report:
        args.report.write_text(report, encoding="utf-8")
    else:
        sys.stdout.write(report)
    return status


if __name__ == "__main__":
    sys.exit(main())
