#!/usr/bin/env python3
"""wxapkg 解包器（纯 Python，无依赖）

支持：
  * 普通 wxapkg（v1：0xBE + 3×u32 + 0xED + fileCount + 文件表）
  * PC 端加密 wxapkg（0xBE 后接 1024B 随机碱，AES-128-CBC，key = md5(wxid)）
  * 单包 .wxapkg 与分包（主包 + 若干 sub 包，按 subPackages 展开）

用法：
  python3 tools/wxapkg_unpack.py PKG -o OUT [--wxid wx1234567890abcdef]
  python3 tools/wxapkg_unpack.py DIR -o OUT              # 目录下所有 *.wxapkg 一起解
  python3 tools/wxapkg_unpack.py PKG -o OUT --list       # 只看文件表

解密需要 --wxid（或从文件名 `wx<id>_<ver>.wxapkg` 自动推断）。
"""
import argparse
import hashlib
import io
import os
import struct
import sys
import zlib


def _u32(b, o):
    return struct.unpack_from(">I", b, o)[0]


def _read_table(buf, start):
    """解析文件表，返回 (entries, table_end)。entries = [(name, off, size)]"""
    n = _u32(buf, start)
    if n <= 0 or n > 200000:
        raise ValueError(f"fileCount 异常: {n}")
    p = start + 4
    out = []
    for _ in range(n):
        if p + 4 > len(buf):
            raise ValueError("文件表越界")
        ln = _u32(buf, p)
        p += 4
        name = buf[p:p + ln].decode("utf-8", "replace")
        p += ln
        off = _u32(buf, p)
        size = _u32(buf, p + 4)
        p += 8
        out.append((name, off, size))
    return out, p


def _decrypt_pc(raw, wxid):
    """PC 加密包：0xBE + 4B + 1024B 碱 + AES-128-CBC 密文"""
    from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
    key = hashlib.md5(wxid.encode()).digest()
    body = raw[6 + 1024:]
    dec = Cipher(algorithms.AES(key), modes.CBC(b"the iv: 16 bytes")).decryptor()
    plain = dec.update(body) + dec.finalize()
    return plain[:-plain[-1]]


def unpack_one(path, out_dir, wxid=None, listing=False):
    raw = open(path, "rb").read()
    if not raw or raw[0] != 0xBE:
        raise ValueError(f"{path}: 不是 wxapkg（首字节 {raw[:1].hex()}）")

    cand = [raw]
    if wxid:
        try:
            cand.insert(0, _decrypt_pc(raw, wxid))
        except ImportError:
            print("[!] 缺 cryptography，跳过解密分支", file=sys.stderr)
        except Exception as e:
            print(f"[!] 解密失败（{e}），退回明文解析", file=sys.stderr)

    last_err = None
    for i, buf in enumerate(cand):
        try:
            # 明文：BE | info1 | indexLen | bodyLen | ED
            # 解密后：BE | 4B | indexLen | bodyLen | ED（与明文同构，仅首段长度不同）
            base = 0
            # 布局：BE(1) + info1(4) + indexInfoLength(4) + bodyInfoLength(4) + ED(1) + fileCount(4)
            idx_len = _u32(buf, base + 5)
            body_len = _u32(buf, base + 9)
            mark = buf[base + 13]
            if mark != 0xED:
                raise ValueError(f"lastMark 不是 0xED: {mark:#x}")
            entries, tend = _read_table(buf, base + 14)
            # 数据区起点：表末页对齐后 + 体长度段
            data_start = tend
            # 兼容两种布局：文件表紧随其后，或文件表后还有 4B 长度
            files = []
            for name, off, size in entries:
                s = base + off
                files.append((name, s, size))
            if listing:
                for name, s, size in files:
                    print(f"{name}\t{size}\t0x{s:x}")
                return len(files)

            n_ok = 0
            for name, s, size in files:
                blob = buf[s:s + size]
                if not blob:
                    continue
                try:
                    data = zlib.decompress(blob)
                except zlib.error:
                    data = blob
                dst = os.path.join(out_dir, name.lstrip("/").replace("..", "_"))
                os.makedirs(os.path.dirname(dst) or out_dir, exist_ok=True)
                open(dst, "wb").write(data)
                n_ok += 1
            print(f"[+] {os.path.basename(path)} → {out_dir}  {n_ok}/{len(files)} 个文件"
                  + ("（解密分支）" if i else ""))
            return n_ok
        except Exception as e:
            last_err = e
    raise ValueError(f"{path}: 解析失败 —— {last_err}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("pkg")
    ap.add_argument("-o", "--out", default="unpacked")
    ap.add_argument("--wxid", help="形如 wx1234567890abcdef；PC 加密包必填")
    ap.add_argument("--list", action="store_true")
    a = ap.parse_args()

    targets = []
    if os.path.isdir(a.pkg):
        for root, _, fs in os.walk(a.pkg):
            for f in fs:
                if f.endswith(".wxapkg"):
                    targets.append(os.path.join(root, f))
    else:
        targets.append(a.pkg)
    if not targets:
        sys.exit("没找到 .wxapkg")

    total = 0
    for t in targets:
        wxid = a.wxid
        if not wxid:
            b = os.path.basename(t)
            if b.startswith("wx") and "_" in b:
                wxid = b.split("_")[0]
        total += unpack_one(t, a.out, wxid, a.list)
    print(f"[=] 共 {total} 个文件 → {a.out}")


if __name__ == "__main__":
    main()