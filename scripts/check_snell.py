#!/usr/bin/env python3
"""Check the official Linux ZIPs without extracting or executing the binaries."""

import argparse
import hashlib
from io import BytesIO
from pathlib import Path
import re
import stat
import subprocess
import sys
import tempfile
import zipfile

INSTALLER = Path(__file__).resolve().parents[1] / "snell-server/install-snell.sh"
NOTES = "https://kb.nssurge.com/surge-knowledge-base/release-notes/snell"
PREFIX = "https://dl.nssurge.com/snell/snell-server-"
# ELF class and e_machine, all little-endian.
BUILDS = {"amd64": (2, 62), "aarch64": (2, 183), "i386": (1, 3)}
VERSION = r"v(?:0|[1-9][0-9]*)(?:\.(?:0|[1-9][0-9]*)){2}"
TARGET = re.compile(rf"^SNELL_VERSION=({VERSION})$", re.M)
PIN = re.compile(r"^[ \t]+arch=(\w+)\n[ \t]+sha=([0-9a-f]{64}) ;;$", re.M)
LINK = re.compile(rf"(?:^|[\s(<]){re.escape(PREFIX)}({VERSION})-linux-([\w-]+)\.zip(?=$|[\s)>])")


def fetch(url):
    # Reject redirects. A regular file lets curl rewind partial downloads on retry.
    with tempfile.TemporaryDirectory() as tmp:
        dest = Path(tmp) / "download"
        subprocess.run([
            "curl", "-q", "--fail", "--silent", "--show-error", "--proto", "=https",
            "--location", "--max-redirs", "0", "--retry", "2", "--connect-timeout", "10",
            "--max-time", "60", "--max-filesize", "33554432", "--output", str(dest), url,
        ], check=True)
        return dest.read_bytes()


def number(version):
    return tuple(map(int, version[1:].split(".")))


def latest(notes):
    links = LINK.findall(notes)
    versions = {v for v, _ in links}
    versions.update(re.findall(rf"^###[ \t]+({VERSION})(?=[ \t]|\r?$)", notes, re.M))
    if not versions:
        raise ValueError("无法从官方发布页识别 Snell 版本")
    version = max(versions, key=number)
    missing = BUILDS.keys() - {arch for v, arch in links if v == version}
    if missing:
        raise ValueError(f"{version} 缺少官方 Linux 下载链接：{', '.join(sorted(missing))}")
    return version


def archive(version, arch):
    return f"{PREFIX}{version}-linux-{arch}.zip"


def digest(version, arch):
    data = fetch(archive(version, arch))
    with zipfile.ZipFile(BytesIO(data)) as package:
        if package.namelist() != ["snell-server"]:
            raise ValueError(f"{arch} 压缩包内容异常")
        info = package.getinfo("snell-server")
        if info.file_size > 64 * 1024 * 1024 or stat.S_IFMT(info.external_attr >> 16) not in (0, stat.S_IFREG):
            raise ValueError(f"{arch} 程序类型或大小异常")
        binary = package.read(info)  # Also verifies the ZIP member CRC.
    elf_class, machine = BUILDS[arch]
    if (len(binary) < 52 or binary[:6] != b"\x7fELF" + bytes([elf_class, 1])
            or int.from_bytes(binary[18:20], "little") != machine):
        raise ValueError(f"{arch} 的 ELF 格式或架构不符")
    if b"\0" + version[1:].encode("ascii") + b"\0" not in binary:
        raise ValueError(f"{arch} 未找到预期的内嵌版本 {version}，请人工核实")
    return hashlib.sha256(data).hexdigest()


def check(installer, apply=False):
    original = installer.read_text(encoding="utf-8")
    targets = TARGET.findall(original)
    pins = PIN.findall(original)
    if (len(targets) != 1 or len(pins) != len(BUILDS) or dict(pins).keys() != BUILDS.keys()
            or original.count("SNELL_VERSION=") != 1 or original.count("sha=") != len(BUILDS)):
        raise ValueError("安装脚本中的版本或架构校验值格式异常")
    current = targets[0]
    version = latest(fetch(NOTES + ".md").decode("utf-8"))
    if number(version) < number(current):
        raise ValueError(f"官方版本 {version} 低于脚本版本 {current}，拒绝降级")

    hashes = {arch: digest(version, arch) for arch in BUILDS}
    if version == current and hashes != dict(pins):
        raise ValueError(f"{version} 同版本安装包的 SHA-256 发生变化，请人工核实")
    if version != current and apply:
        updated = TARGET.sub(f"SNELL_VERSION={version}", original)
        updated = PIN.sub(lambda m: m[0].replace(m[2], hashes[m[1]]), updated)
        installer.write_text(updated, encoding="utf-8")
    return current, version, hashes


def report(current, version, hashes):
    heading = f"{current} → {version}" if current != version else f"{version} 已是最新版本，校验值一致"
    lines = [
        f"## Snell Server {heading}", "",
        f"[官方发布说明]({NOTES}) · SHA-256 由工作流根据官方 ZIP 计算，不代表厂商签名。",
        "", "| Linux 安装包 | SHA-256 |", "| --- | --- |",
    ]
    for arch, value in hashes.items():
        lines.append(f"| [{arch}]({archive(version, arch)}) | `{value}` |")
    if current != version:
        lines += ["", "请审核发布说明、测试版状态、客户端兼容性和配置迁移要求。"
                  "仅更新安装脚本目标版本和三个校验值，不改协议版本，不自动部署。"]
        if number(current)[0] != number(version)[0]:
            lines.append("**跨主版本升级，合并前请检查协议版本和客户端配置生成逻辑。**")
    return "\n".join(lines) + "\n"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apply", action="store_true", help="write verified updates to the installer")
    parser.add_argument("--github-output", type=Path)
    args = parser.parse_args()
    current, version, hashes = check(INSTALLER, args.apply)
    print(report(current, version, hashes), end="")
    if args.github_output:
        with args.github_output.open("a", encoding="utf-8") as output:
            print(f"version={version}", file=output)
            print(f"changed={str(current != version).lower()}", file=output)


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, subprocess.CalledProcessError, zipfile.BadZipFile) as error:
        sys.exit(f"Snell 检查失败：{error}")
