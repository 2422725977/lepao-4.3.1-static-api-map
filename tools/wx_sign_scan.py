#!/usr/bin/env python3
"""小程序请求签名/加密扫描器

输入：解包后的小程序目录（含 app-service.js / common/vendor.js / *.js）
输出：data/wx_sign_spec.json —— 候选签名算法、参与字段、盐、时间戳单位、AES/key 线索

用法：
  python3 tools/wx_sign_scan.py /path/to/unpacked -o data/wx_sign_spec.json
"""
import argparse
import json
import os
import re
import sys

PATTERNS = {
    "sign_assign": re.compile(r"(?:header|headers|params|data)\s*[.\[]\s*['\"]?sign['\"]?\]?\s*=\s*([^;\n]{0,200})"),
    "sign_colon": re.compile(r"sign\s*:\s*([^,}\n]{0,200})"),
    "md5_call": re.compile(r"(?:md5|MD5|hex_md5|md5Hex)\s*\(([^)\n]{0,200})\)"),
    "sha_call": re.compile(r"(?:sha1|sha256|SHA1|SHA256|hmac)\w*\s*\(([^)\n]{0,200})\)"),
    "aes_call": re.compile(r"(?:AES|aes|CryptoJS\.AES|encrypt)\s*(?:\.\w+)?\s*\(([^)\n]{0,240})\)"),
    "key_literal": re.compile(r"(?:key|iv|secret|appSecret|app_secret|salt)\s*[:=]\s*['\"]([A-Za-z0-9+/=_\-]{8,64})['\"]"),
    "timestamp": re.compile(r"(?:timestamp|ts|_t|time)\s*[:=]\s*([^,;\n]{0,80})"),
    "url_literal": re.compile(r"['\"](https?://[^'\"]{6,160})['\"]"),
    "api_path": re.compile(r"['\"](/?[A-Za-z][A-Za-z0-9_]{2,}/[A-Za-z][A-Za-z0-9_/]{2,40})['\"]"),
}

SKIP_DIRS = {".git", "node_modules", "__pycache__"}


def scan(path):
    hits = {k: [] for k in PATTERNS}
    for root, dirs, files in os.walk(path):
        dirs[:] = [d for d in dirs if d not in SKIP_DIRS]
        for f in files:
            if not f.endswith((".js", ".ts", ".wxml", ".json", ".wxs")):
                continue
            fp = os.path.join(root, f)
            try:
                txt = open(fp, encoding="utf-8", errors="replace").read()
            except OSError:
                continue
            for k, rx in PATTERNS.items():
                for m in rx.finditer(txt):
                    line = txt.count("\n", 0, m.start()) + 1
                    hits[k].append({
                        "file": os.path.relpath(fp, path),
                        "line": line,
                        "match": m.group(0)[:240].replace("\n", " "),
                        "group": (m.group(1) if m.groups() else "")[:160],
                    })
    for k in hits:
        seen, out = set(), []
        for h in hits[k]:
            key = (h["file"], h["line"])
            if key in seen:
                continue
            seen.add(key)
            out.append(h)
        hits[k] = out[:300]
    return hits


def summarize(hits):
    spec = {
        "sign_candidates": hits["sign_assign"] + hits["sign_colon"],
        "hash_calls": hits["md5_call"] + hits["sha_call"],
        "aes_candidates": hits["aes_call"],
        "secret_literals": hits["key_literal"],
        "timestamp_sites": hits["timestamp"][:80],
        "hosts": sorted({h["group"] for h in hits["url_literal"]}),
        "api_paths_sample": sorted({h["group"] for h in hits["api_path"]})[:300],
        "counts": {k: len(v) for k, v in hits.items()},
    }
    return spec


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("dir")
    ap.add_argument("-o", "--out", default="data/wx_sign_spec.json")
    a = ap.parse_args()
    if not os.path.isdir(a.dir):
        sys.exit(f"不是目录: {a.dir}")
    hits = scan(a.dir)
    spec = summarize(hits)
    os.makedirs(os.path.dirname(a.out) or ".", exist_ok=True)
    json.dump({"root": os.path.abspath(a.dir), "spec": spec, "raw": hits},
              open(a.out, "w"), ensure_ascii=False, indent=1)
    print(f"[+] {a.out}")
    print("   counts:", json.dumps(spec["counts"], ensure_ascii=False))
    print("   hosts:", ", ".join(spec["hosts"][:8]) or "-")
    for c in spec["sign_candidates"][:6]:
        print(f"   sign@ {c['file']}:{c['line']}  {c['match'][:110]}")


if __name__ == "__main__":
    main()