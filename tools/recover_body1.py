#!/usr/bin/env python3
"""recover_body1.py — 从剥头融合 dex 中恢复 body1 的类结构、方法表映射与 smali。

壳只摘头，`string_ids`/`type_ids`/`class_defs`/`class_data`/`code_item` 都在，只是
`method_ids` 被拆成"记录 + 随机垃圾"交错的两段，并且整体按 (class_idx, name_idx) 排序。
本脚本：

1. 严格校验扫出 class_defs（描述符/父类/源码名/class_data 全自洽）
2. 抢救式抽出 method_ids：正向 + 反向走，允许 4..256 字节垃圾插入
3. 用"类的方法块长度 == class_data 方法数"投票校准表起始索引
4. 输出 classes.json（类/方法/字节码元信息）与 smali（含操作码解码）

用法:
    python3 recover_body1.py classes.dex --outdir ../data/dex_recovery
"""
from __future__ import annotations

import argparse
import json
import os
import re
import struct
import sys
from collections import Counter

BASE = 0x2650
BODY_END = 0x984300
S_CNT = 59825
T_CNT = 12790
SEED = 0x121E48          # 已知在表内（校准投票得 index 23707 的位置）
DESC_RE = re.compile(r'^L[A-Za-z0-9_$/]+;$')
IDENT_RE = re.compile(r'^[A-Za-z_$][A-Za-z0-9_$]*$')

# Dalvik 指令格式：只覆盖实际会碰到的形态，未列出的按 .raw 输出
FMT = {}
def _f(ops, fmt):
    for o in ops:
        FMT[o] = fmt
_f(range(0x01, 0x0A), '12x')      # move
_f([0x01, 0x04, 0x07], '12x')
FMT.update({
    0x00: '10x',
    0x02: '22x', 0x05: '22x', 0x08: '22x', 0x09: '22x',
    0x03: '32x', 0x06: '32x',
    0x0A: '11x', 0x0B: '11x', 0x0C: '11x',
    0x0D: '11x', 0x0E: '11x', 0x0F: '11x',
    0x10: '11x', 0x11: '11x', 0x12: '11x',
    0x13: '21s', 0x14: '31i', 0x15: '21h',
    0x16: '21s', 0x17: '31i', 0x18: '51l', 0x19: '21h',
    0x1A: '21c', 0x1B: '31c', 0x1C: '21c', 0x1D: '11x',
    0x1E: '11x', 0x1F: '21c', 0x20: '22c', 0x21: '12x',
    0x22: '21c', 0x23: '22c', 0x24: '35c', 0x25: '3rc', 0x26: '31t',
    0x27: '11x', 0x28: '10t', 0x29: '20t', 0x2A: '30t',
    0x2B: '31t', 0x2C: '31t', 0x2D: '23x', 0x2E: '23x',
    0x2F: '23x', 0x30: '23x', 0x31: '23x',
    0x32: '22t', 0x33: '22t', 0x34: '22t', 0x35: '22t', 0x36: '22t', 0x37: '22t',
    0x38: '21t', 0x39: '21t', 0x3A: '21t', 0x3B: '21t', 0x3C: '21t', 0x3D: '21t',
    0x3E: '10x', 0x43: '10x', 0x73: '10x', 0x79: '10x', 0x7A: '12x', 0x7B: '12x',
    0x44: '23x', 0x45: '23x', 0x46: '23x', 0x47: '23x', 0x48: '23x', 0x49: '23x',
    0x4A: '23x', 0x4B: '23x', 0x4C: '23x', 0x4D: '23x', 0x4E: '23x', 0x4F: '23x',
    0x50: '23x', 0x51: '23x', 0x52: '23x', 0x53: '23x', 0x54: '23x', 0x55: '23x',
    0x56: '23x', 0x57: '23x', 0x58: '23x', 0x59: '23x', 0x5A: '23x', 0x5B: '23x',
    0x5C: '23x', 0x5D: '23x', 0x5E: '23x', 0x5F: '23x', 0x60: '23x', 0x61: '23x',
    0x62: '23x', 0x63: '23x', 0x64: '23x', 0x65: '23x', 0x66: '23x', 0x67: '23x',
    0x68: '23x', 0x69: '23x', 0x6A: '23x', 0x6B: '23x', 0x6C: '23x', 0x6D: '23x',
    0x6E: '35c', 0x6F: '35c', 0x70: '35c', 0x71: '35c', 0x72: '35c',
    0x74: '35c', 0x75: '35c', 0x76: '35c', 0x77: '35c', 0x78: '35c',
    0x7C: '12x', 0x7D: '12x', 0x7E: '12x', 0x7F: '12x', 0x80: '12x', 0x81: '12x',
    0x82: '12x', 0x83: '12x', 0x84: '12x', 0x85: '12x', 0x86: '12x', 0x87: '12x',
    0x88: '12x', 0x89: '12x', 0x8A: '12x', 0x8B: '12x', 0x8C: '12x', 0x8D: '12x',
    0x8E: '12x', 0x8F: '12x', 0x90: '23x', 0x91: '23x', 0x92: '23x', 0x93: '23x',
    0x94: '23x', 0x95: '23x', 0x96: '23x', 0x97: '23x', 0x98: '23x', 0x99: '23x',
    0x9A: '23x', 0x9B: '23x', 0x9C: '23x', 0x9D: '23x', 0x9E: '23x', 0x9F: '23x',
    0xA0: '23x', 0xA1: '23x', 0xA2: '23x', 0xA3: '23x', 0xA4: '23x', 0xA5: '23x',
    0xA6: '23x', 0xA7: '23x', 0xA8: '23x', 0xA9: '23x', 0xAA: '23x', 0xAB: '23x',
    0xAC: '23x', 0xAD: '23x', 0xAE: '23x', 0xAF: '23x',
    0xB0: '12x', 0xB1: '12x', 0xB2: '12x', 0xB3: '12x', 0xB4: '12x', 0xB5: '12x',
    0xB6: '12x', 0xB7: '12x', 0xB8: '12x', 0xB9: '12x',
    0xBA: '12x', 0xBB: '12x', 0xBC: '12x', 0xBD: '12x', 0xBE: '12x', 0xBF: '12x',
    0xC0: '12x', 0xC1: '12x', 0xC2: '22c', 0xC3: '22c', 0xC4: '22c', 0xC5: '22c',
    0xC6: '22c', 0xC7: '22c', 0xC8: '22c', 0xC9: '22c', 0xCA: '22c', 0xCB: '22c',
    0xCC: '22c', 0xCD: '22c', 0xCE: '22c', 0xCF: '22c', 0xD0: '22s', 0xD1: '22s',
    0xD2: '22s', 0xD3: '22s', 0xD4: '22s', 0xD5: '22s', 0xD6: '22s', 0xD7: '22s',
    0xD8: '22b', 0xD9: '22b', 0xDA: '22b', 0xDB: '22b', 0xDC: '22b', 0xDD: '22b',
    0xDE: '22b', 0xDF: '22b', 0xE0: '22b', 0xE1: '22b', 0xE2: '22b',
    0xFA: '45cc', 0xFB: '4rcc', 0xFC: '35c', 0xFD: '3rc', 0xFE: '21c', 0xFF: '21c',
})
SIZE = {'10x': 1, '12x': 1, '11n': 1, '11x': 1, '10t': 1,
        '20t': 2, '22x': 2, '21s': 2, '21h': 2, '21t': 2, '21c': 2, '23x': 2,
        '22b': 2, '22s': 2, '22t': 2, '22c': 2, '22cs': 2,
        '32x': 3, '30t': 3, '31i': 3, '31c': 3, '31t': 3, '35c': 3, '3rc': 3, '22b': 2,
        '45cc': 4, '4rcc': 4, '51l': 5}
NAMES = {
 0x00:'nop',0x01:'move',0x02:'move/from16',0x03:'move/16',0x04:'move-wide',
 0x05:'move-wide/from16',0x06:'move-wide/16',0x07:'move-object',0x08:'move-object/from16',
 0x09:'move-object/16',0x0a:'move-result',0x0b:'move-result-wide',0x0c:'move-result-object',
 0x0d:'move-exception',0x0e:'return-void',0x0f:'return',0x10:'return-wide',
 0x11:'return-object',0x12:'const/4',0x13:'const/16',0x14:'const',0x15:'const/high16',
 0x16:'const-wide/16',0x17:'const-wide/32',0x18:'const-wide',0x19:'const-wide/high16',
 0x1a:'const-string',0x1b:'const-string/jumbo',0x1c:'const-class',0x1d:'monitor-enter',
 0x1e:'monitor-exit',0x1f:'check-cast',0x20:'instance-of',0x21:'array-length',
 0x22:'new-instance',0x23:'new-array',0x24:'filled-new-array',0x25:'filled-new-array/range',
 0x26:'fill-array-data',0x27:'throw',0x28:'goto',0x29:'goto/16',0x2a:'goto/32',
 0x2b:'packed-switch',0x2c:'sparse-switch',
 0x2d:'cmpl-float',0x2e:'cmpg-float',0x2f:'cmpl-double',0x30:'cmpg-double',0x31:'cmp-long',
 0x32:'if-eq',0x33:'if-ne',0x34:'if-lt',0x35:'if-ge',0x36:'if-gt',0x37:'if-le',
 0x38:'if-eqz',0x39:'if-nez',0x3a:'if-ltz',0x3b:'if-gez',0x3c:'if-gtz',0x3d:'if-lez',
 0x44:'aget',0x45:'aget-wide',0x46:'aget-object',0x47:'aget-boolean',0x48:'aget-byte',
 0x49:'aget-char',0x4a:'aget-short',0x4b:'aput',0x4c:'aput-wide',0x4d:'aput-object',
 0x4e:'aput-boolean',0x4f:'aput-byte',0x50:'aput-char',0x51:'aput-short',
 0x52:'iget',0x53:'iget-wide',0x54:'iget-object',0x55:'iget-boolean',0x56:'iget-byte',
 0x57:'iget-char',0x58:'iget-short',0x59:'iput',0x5a:'iput-wide',0x5b:'iput-object',
 0x5c:'iput-boolean',0x5d:'iput-byte',0x5e:'iput-char',0x5f:'iput-short',
 0x60:'sget',0x61:'sget-wide',0x62:'sget-object',0x63:'sget-boolean',0x64:'sget-byte',
 0x65:'sget-char',0x66:'sget-short',0x67:'sput',0x68:'sput-wide',0x69:'sput-object',
 0x6a:'sput-boolean',0x6b:'sput-byte',0x6c:'sput-char',0x6d:'sput-short',
 0x6e:'invoke-virtual',0x6f:'invoke-super',0x70:'invoke-direct',0x71:'invoke-static',
 0x72:'invoke-interface',0x74:'invoke-virtual/range',0x75:'invoke-super/range',
 0x76:'invoke-direct/range',0x77:'invoke-static/range',0x78:'invoke-interface/range',
 0x7b:'neg-int',0x7c:'not-int',0x7d:'neg-long',0x7e:'not-long',0x7f:'neg-float',
 0x80:'neg-double',0x81:'int-to-long',0x82:'int-to-float',0x83:'int-to-double',
 0x84:'long-to-int',0x85:'long-to-float',0x86:'long-to-double',0x87:'float-to-int',
 0x88:'float-to-long',0x89:'float-to-double',0x8a:'double-to-int',0x8b:'double-to-long',
 0x8c:'double-to-float',0x8d:'int-to-byte',0x8e:'int-to-char',0x8f:'int-to-short',
 0x90:'add-int',0x91:'sub-int',0x92:'mul-int',0x93:'div-int',0x94:'rem-int',
 0x95:'and-int',0x96:'or-int',0x97:'xor-int',0x98:'shl-int',0x99:'shr-int',
 0x9a:'ushr-int',0x9b:'add-long',0x9c:'sub-long',0x9d:'mul-long',0x9e:'div-long',
 0x9f:'rem-long',0xa0:'and-long',0xa1:'or-long',0xa2:'xor-long',0xa3:'shl-long',
 0xa4:'shr-long',0xa5:'ushr-long',0xa6:'add-float',0xa7:'sub-float',0xa8:'mul-float',
 0xa9:'div-float',0xaa:'rem-float',0xab:'add-double',0xac:'sub-double',0xad:'mul-double',
 0xae:'div-double',0xaf:'rem-double',
 0xb0:'add-int/2addr',0xb1:'sub-int/2addr',0xb2:'mul-int/2addr',0xb3:'div-int/2addr',
 0xb4:'rem-int/2addr',0xb5:'and-int/2addr',0xb6:'or-int/2addr',0xb7:'xor-int/2addr',
 0xb8:'shl-int/2addr',0xb9:'shr-int/2addr',0xba:'ushr-int/2addr',0xbb:'add-long/2addr',
 0xbc:'sub-long/2addr',0xbd:'mul-long/2addr',0xbe:'div-long/2addr',0xbf:'rem-long/2addr',
 0xc0:'and-long/2addr',0xc1:'or-long/2addr',0xc2:'xor-long/2addr',0xc3:'shl-long/2addr',
 0xc4:'shr-long/2addr',0xc5:'ushr-long/2addr',0xc6:'add-float/2addr',0xc7:'sub-float/2addr',
 0xc8:'mul-float/2addr',0xc9:'div-float/2addr',0xca:'rem-float/2addr',
 0xcb:'add-double/2addr',0xcc:'sub-double/2addr',0xcd:'mul-double/2addr',
 0xce:'div-double/2addr',0xcf:'rem-double/2addr',
 0xd0:'add-int/lit16',0xd1:'rsub-int',0xd2:'mul-int/lit16',0xd3:'div-int/lit16',
 0xd4:'rem-int/lit16',0xd5:'and-int/lit16',0xd6:'or-int/lit16',0xd7:'xor-int/lit16',
 0xd8:'add-int/lit8',0xd9:'rsub-int/lit8',0xda:'mul-int/lit8',0xdb:'div-int/lit8',
 0xdc:'rem-int/lit8',0xdd:'and-int/lit8',0xde:'or-int/lit8',0xdf:'xor-int/lit8',
 0xe0:'shl-int/lit8',0xe1:'shr-int/lit8',0xe2:'ushr-int/lit8',
 0xfa:'invoke-polymorphic',0xfb:'invoke-polymorphic/range',
 0xfc:'invoke-custom',0xfd:'invoke-custom/range',0xfe:'const-method-handle',0xff:'const-method-type',
}


class Dex:
    def __init__(self, path: str):
        self.b = open(path, 'rb').read()
        self.s_off = 0x2A50          # string_ids 表起点（绝对）
        self.t_off = 0x3D114         # type_ids 表起点（绝对）
        self._sc: dict[int, str] = {}
        # type_ids[i] 是 string_ids 的下标，要再跳一层才是 string_data 偏移
        self.desc = [self.string(self._u4(self.t_off + 4 * i)) for i in range(T_CNT)]

    def _u1(self, o): return self.b[o]
    def _u2(self, o): return struct.unpack_from('<H', self.b, o)[0]
    def _u4(self, o): return struct.unpack_from('<I', self.b, o)[0]

    def uleb(self, p):
        v = s = 0
        while True:
            x = self.b[p]; p += 1; v |= (x & 0x7F) << s; s += 7
            if not x & 0x80:
                return v, p

    def sleb(self, p):
        v = s = 0; x = 0
        while True:
            x = self.b[p]; p += 1; v |= (x & 0x7F) << s; s += 7
            if not x & 0x80:
                break
        if s < 32 and x & 0x40:
            v |= -(1 << s)
        return v, p

    def _string(self, off: int) -> str:
        """与 body1 提取脚本一致的 MUTF-8 解码：长度按 UTF-16 码元，取字节切片后解码。"""
        try:
            n, p = self.uleb(off + BASE)
            if n <= 0 or n > 400:
                return '\x00bad'
            return self.b[p:p + n].decode('utf-8', 'replace')
        except Exception:
            return '\x00bad'

    def string(self, i: int) -> str:
        if i in self._sc:
            return self._sc[i]
        v = self._string(self._u4(self.s_off + 4 * i)) if i < S_CNT else '\x00bad'
        self._sc[i] = v
        return v


def scan_classes(d: Dex):
    """严格校验扫 class_defs。"""
    ok_desc = [bool(DESC_RE.match(x or '')) for x in d.desc]
    out = {}
    for o in range(BASE, BODY_END - 32, 4):
        cid = d._u4(o)
        if cid >= T_CNT or not ok_desc[cid]:
            continue
        acc = d._u4(o + 4)
        if acc > 0x7FFF:
            continue
        sup = d._u4(o + 8)
        if sup != 0xFFFFFFFF and (sup >= T_CNT or not ok_desc[sup]):
            continue
        src = d._u4(o + 16); cdo = d._u4(o + 24); svo = d._u4(o + 28)
        if cdo == 0 or cdo >= BODY_END - BASE:
            continue
        p = BASE + cdo
        try:
            sf, p = d.uleb(p); inf, p = d.uleb(p); dm, p = d.uleb(p); vm, p = d.uleb(p)
        except Exception:
            continue
        if sf > 1500 or inf > 3000 or dm > 3000 or vm > 3000:
            continue
        if cid in out:
            continue
        out[cid] = {'cid': cid, 'desc': d.desc[cid], 'acc': acc,
                    'super': None if sup == 0xFFFFFFFF else d.desc[sup],
                    'src': d.string(src) if src < S_CNT else None, 'cdo': cdo,
                    'sv': svo, 'sf': sf, 'inf': inf, 'dm': dm, 'vm': vm, 'off': o}
    return [out[k] for k in sorted(out)]


def parse_class_data(d: Dex, c: dict):
    p = BASE + c['cdo']
    sf, p = d.uleb(p); inf, p = d.uleb(p); dm, p = d.uleb(p); vm, p = d.uleb(p)
    idx = 0
    fields = []
    for _ in range(sf + inf):
        dd, p = d.uleb(p); aa, p = d.uleb(p); idx += dd
        fields.append((idx, aa))
    methods = []
    for kind, n in (('direct', dm), ('virtual', vm)):
        idx = 0
        for _ in range(n):
            dd, p = d.uleb(p); aa, p = d.uleb(p); co, p = d.uleb(p); idx += dd
            methods.append({'idx': idx, 'acc': aa, 'code': co, 'kind': kind})
    return fields, methods


def code_meta(d: Dex, off: int) -> dict:
    """只要元信息时不复制指令字节、不解析 try/handler，速度快一个量级。"""
    p = BASE + off
    return {'regs': d._u2(p), 'ins': d._u2(p + 2), 'outs': d._u2(p + 4),
            'tries': d._u2(p + 6), 'insns_size': d._u4(p + 12)}


def code_info(d: Dex, off: int):
    p = BASE + off
    regs, ins, outs, tries = d._u2(p), d._u2(p + 2), d._u2(p + 4), d._u2(p + 6)
    dbg = d._u4(p + 8); n = d._u4(p + 12)
    insns = d.b[p + 16: p + 16 + 2 * n]
    return {'regs': regs, 'ins': ins, 'outs': outs, 'tries': tries, 'dbg': dbg,
            'insns_size': n, 'insns': insns}


def salvage(d: Dex):
    """正反两向抢救 method_ids，返回 (records, seed_index_hint)。"""
    ok_desc = [bool(DESC_RE.match(x or '')) for x in d.desc]
    def rec(o):
        ci = d._u2(o)
        if ci >= T_CNT or not ok_desc[ci]:
            return None
        pi, ni = d._u2(o + 2), d._u4(o + 4)
        if pi >= 20000 or ni >= S_CNT or not IDENT_RE.match(d.string(ni) or ''):
            return None
        return (ci, pi, ni)
    if rec(SEED) is None:
        return [], 0
    fwd = [(SEED, rec(SEED))]
    p = SEED
    while p + 8 < BODY_END:
        if rec(p + 8):
            p += 8; fwd.append((p, rec(p))); continue
        f = None
        for k in range(4, 257, 4):
            if rec(p + k) and rec(p + k + 8) and rec(p + k + 16):
                f = k; break
        if f is None:
            break
        p += f; fwd.append((p, rec(p)))
    cur = rec(SEED); p = SEED; back = []
    while p > BASE + 0x400 and len(back) < 24000:
        cand = None
        for k in range(8, 257, 4):
            q = p - k
            if q <= BASE:
                break
            rc = rec(q)
            if rc is None:
                continue
            ci, pi, ni = rc
            if ci < cur[0] or (ci == cur[0] and (ni < cur[2] or (ni == cur[2] and pi < cur[1]))):
                if rec(q - 8) and rec(q - 16):
                    cand = (q, rc); break
        if cand is None:
            break
        p, cur = cand; back.append((p, cur))
    back.reverse()
    return back + fwd, len(back)


def calibrate(records, methods_by_class):
    """用"块长 == class_data 方法数"投票求表起始索引。"""
    cnt = {c: len(v) for c, v in methods_by_class.items()}
    blocks = []
    i = 0
    while i < len(records):
        j = i
        while j + 1 < len(records) and records[j + 1][1][0] == records[i][1][0]:
            j += 1
        blocks.append((i, records[i][1][0], j - i + 1))
        i = j + 1
    votes = Counter()
    hit = 0
    for a, t, L in blocks:
        if t in cnt and cnt[t] == L and L >= 2:
            ids = sorted(methods_by_class[t])
            votes[ids[0] - a] += 1
            hit += 1
    if not votes:
        return None, 0, 0
    best, n = votes.most_common(1)[0]
    return best, n, hit


def fmt_insns(d: Dex, methods: dict, insns: bytes, base_pc: int = 0) -> list[str]:
    out = []
    i = 0
    n = min(len(insns) // 2, 4000)      # 上限保护：异常大的 insns_size 直接截断
    while i < n:
        u = struct.unpack_from('<H', insns, 2 * i)[0]
        op = u & 0xFF
        if op == 0 and (u >> 8) == 0:
            i += 1
            continue
        f = FMT.get(op, '10x')
        sz = SIZE.get(f, 1)
        raw = insns[2 * i: 2 * (i + sz)]
        if len(raw) < 2 * sz:
            out.append('    %04x: .truncated' % (base_pc + i))
            break
        name = NAMES.get(op, '.op_%02x' % op)
        arg = ''
        if f == '21c':
            ix = struct.unpack_from('<H', raw, 2)[0]
            if op == 0x1a:
                arg = 'v%d, "%s"' % (u >> 8, d.string(ix))
            elif op in (0x1c, 0x1f, 0x22, 0x23, 0x24, 0x25):
                arg = 'v%d, %s' % (u >> 8, d.desc[ix] if ix < T_CNT else '?')
            else:
                arg = 'v%d, #%d' % (u >> 8, ix)
        elif f == '22c':
            ix = struct.unpack_from('<H', raw, 2)[0]
            arg = 'v%d, v%d, idx#%d' % (u >> 8, u >> 12 if False else (u >> 8) & 0xF, ix)
            arg = 'v%d, v%d, idx#%d' % (u & 0xF, (u >> 8) & 0xF, ix)
        elif f in ('35c', '3rc'):
            ix = struct.unpack_from('<H', raw, 2)[0]
            cnt = (u >> 12) & 0xF
            regs = []
            if f == '35c':
                g = (u >> 8) & 0xF
                regs = [raw[4] & 0xF, (raw[4] >> 4) & 0xF, raw[5] & 0xF, (raw[5] >> 4) & 0xF, g]
            else:
                first = raw[4]
                regs = list(range(first, first + cnt))
            tgt = methods.get(ix)
            if tgt:
                cls = d.desc[tgt[0]] if tgt[0] < T_CNT else '?'
                label = '%s->%s' % (cls.split('/')[-1][:-1], d.string(tgt[2]))
            else:
                label = 'method@%d' % ix
            arg = '{%s}, %s' % (', '.join('v%d' % r for r in regs[:cnt]), label)
        elif f == '11x':
            arg = 'v%d' % (u >> 8)
        elif f == '12x':
            arg = 'v%d, v%d' % (u & 0xF, (u >> 8) & 0xF)
        elif f == '23x':
            arg = 'v%d, v%d, v%d' % (u >> 8, raw[2], raw[3])
        elif f == '21s':
            arg = 'v%d, #%d' % (u >> 8, struct.unpack_from('<h', raw, 2)[0])
        elif f == '31i':
            arg = 'v%d, #%d' % (u >> 8, struct.unpack_from('<i', raw, 2)[0])
        elif f == '21t':
            arg = 'v%d, :%+d' % (u >> 8, struct.unpack_from('<h', raw, 2)[0])
        elif f == '22t':
            arg = 'v%d, v%d, :%+d' % (u & 0xF, (u >> 8) & 0xF, struct.unpack_from('<h', raw, 2)[0])
        elif f == '10t':
            arg = ':%+d' % (struct.unpack_from('<b', raw, 1)[0])
        elif f == '22x':
            arg = 'v%d, v%d' % (u >> 8, struct.unpack_from('<H', raw, 2)[0])
        elif f == '32x':
            arg = 'v%d, v%d' % (u >> 8, struct.unpack_from('<H', raw, 2)[0])
        elif f == '22b':
            arg = 'v%d, v%d, #%d' % (u >> 8, raw[2], struct.unpack_from('<b', raw, 3)[0])
        elif f == '22s':
            arg = 'v%d, v%d, #%d' % (u & 0xF, (u >> 8) & 0xF, struct.unpack_from('<h', raw, 2)[0])
        out.append('    %04x: %-22s %s' % (base_pc + i, name, arg))
        i += sz
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('dex')
    ap.add_argument('--outdir', default='data/dex_recovery')
    ap.add_argument('--smali-pattern', default=r'ar_run|SchoolRun|SportTask|Running|RunTask|SignUp|SportsGrade')
    a = ap.parse_args()

    import time as _t
    global T0
    T0 = _t.time()
    d = Dex(a.dex)
    classes = scan_classes(d)
    print('class_defs: %d' % len(classes))

    mbc: dict[int, list[int]] = {}
    for c in classes:
        fields, methods = parse_class_data(d, c)
        c['fields'] = fields
        c['methods'] = methods
        mbc[c['cid']] = [m['idx'] for m in methods]
    print('methods total: %d' % sum(len(v) for v in mbc.values()))

    records, back_count = salvage(d)
    print('salvage: %d records (back %d)' % (len(records), back_count))
    if not records:
        print('salvage failed'); return 1
    start, votes, hits = calibrate(records, mbc)
    print('calibrated start index: %s (votes %d / blocks %d)' %
          (hex(start) if start is not None else None, votes, hits))

    table = {}
    if start is not None:
        for k, (o, rc) in enumerate(records):
            table[start + k] = rc
    print('named method entries: %d' % len(table))

    os.makedirs(a.outdir, exist_ok=True)
    out = []
    pat = re.compile(a.smali_pattern)
    smali_dir = os.path.join(a.outdir, 'smali')
    os.makedirs(smali_dir, exist_ok=True)
    written = 0
    for idx_c, c in enumerate(classes):
        if idx_c % 1000 == 0:
            print('  ...%d/%d (%.0fs)' % (idx_c, len(classes), __import__('time').time() - T0))
        ent = {'desc': c['desc'], 'acc': c['acc'], 'super': c['super'], 'src': c['src'],
               'fields': len(c['fields']), 'methods': []}
        for m in c['methods']:
            mi = table.get(m['idx'])
            rec = {'idx': m['idx'], 'acc': m['acc'], 'kind': m['kind'], 'code_off': m['code'],
                   'name': mi[2] and d.string(mi[2]) if mi else None,
                   'decl': d.desc[mi[0]] if mi else None,
                   'proto': mi[1] if mi else None}
            if m['code'] and m['code'] < BODY_END - BASE - 16:
                ci = code_meta(d, m['code'])
                rec.update({'regs': ci['regs'], 'ins': ci['ins'], 'outs': ci['outs'],
                            'tries': ci['tries'], 'insns_size': ci['insns_size']})
            ent['methods'].append(rec)
        out.append(ent)
        if pat.search(c['desc']) and c['methods']:
            lines = ['.class %s %s' % (hex(c['acc']), c['desc']),
                     '.super %s' % (c['super'] or 'Ljava/lang/Object;')]
            if c['src']:
                lines.append('.source "%s"' % c['src'])
            lines.append('')
            for m in ent['methods']:
                nm = m['name'] or ('method_%x' % m['idx'])
                mi = table.get(m['idx'])
                lines.append('.method %s %s%s' % (hex(m['acc']), nm, '()'))
                if m['code_off'] and m['code_off'] < BODY_END - BASE - 16 and m.get('insns_size', 0) <= 20000:
                    ci = code_info(d, m['code_off'])
                    lines.append('    .registers %d' % ci['regs'])
                    lines.extend(fmt_insns(d, table, ci['insns']))
                else:
                    lines.append('    # no code')
                lines.append('.end method')
                lines.append('')
            fn = c['desc'][1:-1].replace('/', '_').replace('$', '_D') + '.smali'
            open(os.path.join(smali_dir, fn), 'w').write('\n'.join(lines) + '\n')
            written += 1
    print('smali files: %d' % written)

    with open(os.path.join(a.outdir, 'classes_body1.json'), 'w') as f:
        json.dump(out, f, ensure_ascii=False, indent=0)
    stats = {'base': hex(BASE), 'body_end': hex(BODY_END), 'classes': len(classes),
             'methods': sum(len(v) for v in mbc.values()),
             'named_entries': len(table), 'table_start': start,
             'salvage_records': len(records), 'calib_votes': votes, 'calib_blocks': hits,
             'smali_files': written}
    with open(os.path.join(a.outdir, 'recovery_stats.json'), 'w') as f:
        json.dump(stats, f, ensure_ascii=False, indent=2)
    print(json.dumps(stats, ensure_ascii=False))


if __name__ == '__main__':
    sys.exit(main())