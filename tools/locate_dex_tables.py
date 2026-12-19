#!/usr/bin/env python3
"""locate_dex_tables.py — 从被剥掉 DEX 头的多 dex 融合体里定位每一张字符串表。

背景：爱加密系壳把业务 dex 体拼接在壳 dex 之后，并抹掉每个体的 DEX 头。
但 string_ids 表本身是"严格升序的 u4 偏移数组"，这个特征活着，所以可以把它找回来。

用法:
    python3 locate_dex_tables.py classes.dex            # 打印表
    python3 locate_dex_tables.py classes.dex -o out.json

输出字段:
    string_ids_off  表在文件中的偏移
    dex_base        dex 体基址（表通常位于 base + 0x400）
    count           表项数
    parse_rate      抽样复验的解析成功率
    first/last      首尾字符串（用于人工确认是否解对了）
    max_dex_off     表中最大偏移（≈ 该 dex 体的数据长度）

依赖: numpy（可选，加速扫描）；纯 Python 亦可跑，只是慢。
"""
import argparse
import json
import os
import struct
import sys

MIN_RUN = 5000          # 一张真表至少这么多项
BASE_SCAN = (-0x4000, 0x8000, 4)
PROBE = 60              # 求 base 时用的探针表项数
VERIFY = 4000           # 复验表项数


def uleb128(buf, pos):
    """读 uleb128，返回 (值, 新位置)。"""
    val = shift = 0
    for _ in range(5):
        b = buf[pos]
        val |= (b & 0x7F) << shift
        pos += 1
        if not b & 0x80:
            return val, pos
        shift += 7
    return val, pos


def parse_string(buf, off, limit):
    """按 uleb128 长度 + MUTF-8 + NUL 解一条字符串；失败返回 None。"""
    if off < 0 or off + 6 > limit:
        return None
    try:
        n, p = uleb128(buf, off)
    except IndexError:
        return None
    if n == 0 or n > 0x5FFFF or p + n >= limit:
        return None
    raw = buf[p:p + n]
    if buf[p + n] != 0:
        return None
    try:
        # MUTF-8 与 UTF-8 绝大多数情况一致；非法序列判失败
        return raw.decode('utf-8', 'strict')
    except UnicodeDecodeError:
        return None


def candidate_runs(buf, limit):
    """找出所有"连续升序、增量有限、值落在文件内"的 u4 run，返回 (start, length) 列表。"""
    try:
        import numpy as np
    except ImportError:
        return _candidate_runs_py(buf, limit)

    body = buf[: limit - (limit % 4)]
    arr = np.frombuffer(body, dtype='<u4')
    valid = (arr > 0x70) & (arr < limit - 0x10)
    # 相邻增量必须在 (0, 0x40000)
    diff = arr[1:].astype('int64') - arr[:-1].astype('int64')
    good = valid[:-1] & valid[1:] & (diff > 0) & (diff < 0x40000)
    if not good.any():
        return []
    # 把 good 里的连续 True 段切成 run，并扩成 [start, end]
    idx = np.flatnonzero(good)
    breaks = np.flatnonzero(np.diff(idx) > 1)
    starts = np.concatenate(([idx[0]], idx[breaks + 1]))
    ends = np.concatenate((idx[breaks], [idx[-1]]))
    runs = [(int(s) * 4, int(e - s + 1) + 1) for s, e in zip(starts, ends)]
    return [r for r in runs if r[1] >= MIN_RUN]


def _candidate_runs_py(buf, limit):
    """无 numpy 时的退路：朴素扫描。"""
    n = (limit - 4) // 4
    arr = struct.unpack_from('<%dI' % n, buf, 0)
    runs, s = [], None
    for i in range(n - 1):
        a, b = arr[i], arr[i + 1]
        ok = 0x70 < a < b < limit - 0x10 and (b - a) < 0x40000
        if ok:
            if s is None:
                s = i
            continue
        if s is not None and i - s + 1 >= MIN_RUN:
            runs.append((s * 4, i - s + 1))
        s = None
    return runs


def derive_base(buf, run_off, count, limit):
    """求让表项能解出字符串的 dex 基址。返回 (base, rate)。"""
    probe = list(range(0, min(count, PROBE)))
    best = (None, 0.0)
    for base in range(*BASE_SCAN):
        ok = 0
        for i in probe:
            v = struct.unpack_from('<I', buf, run_off + 4 * i)[0]
            if parse_string(buf, v + base, limit) is not None:
                ok += 1
        rate = ok / len(probe)
        if rate > best[1]:
            best = (base, rate)
        if rate == 1.0:
            break
    return best


def verify(buf, run_off, count, base, limit):
    step = max(1, count // VERIFY)
    good = total = 0
    for i in range(0, count, step):
        v = struct.unpack_from('<I', buf, run_off + 4 * i)[0]
        total += 1
        if parse_string(buf, v + base, limit) is not None:
            good += 1
    return good / total if total else 0.0


def find_tables(path, limit=None, verbose=True):
    """返回所有候选表（含未解出的），用 kind 标注分类。

    kind:
      string_ids   偏移表可线性寻址，按 DEX 规范能解出字符串（rate >= 0.9）
      type_ids     run 单调且值很小，是 type_ids 而不是 string_ids
      unresolved   形态像 string_ids（长 run、增量大）但偏移在文件里对不上
                   —— 壳把该 dex 体的 string_data 打散了，偏移表无意义
    """
    with open(path, 'rb') as f:
        buf = f.read()
    limit = limit or len(buf)
    out = []
    for off, count in sorted(candidate_runs(buf, limit)):
        if any(abs(off - t['string_ids_off']) < 0x10000 for t in out):
            continue
        base, rate = derive_base(buf, off, count, limit)
        v_rate = verify(buf, off, count, base, limit) if base is not None else 0.0
        vals = [struct.unpack_from('<I', buf, off + 4 * i)[0] for i in range(count)]
        if v_rate >= 0.9:
            kind = 'string_ids'
        elif max(vals) < 0x20000:
            kind = 'type_ids'
        else:
            kind = 'unresolved'
        first = last = None
        if kind == 'string_ids':
            for i in range(count):
                s = parse_string(buf, vals[i] + base, limit)
                if s is not None:
                    if first is None:
                        first = s
                    last = s
        out.append({
            'kind': kind,
            'string_ids_off': off,
            'string_ids_off_hex': hex(off),
            'dex_base': base,
            'dex_base_hex': hex(base) if base is not None else None,
            'delta_from_base': (off - base) if base is not None else None,
            'count': count,
            'parse_rate': round(v_rate, 4),
            'min_value': min(vals),
            'max_value': max(vals),
            'first': first,
            'last': last,
            'max_dex_off': max(vals) if kind == 'string_ids' else None,
        })
        if verbose:
            print('%-11s @0x%-8x base=%-9s count=%-6d rate=%.3f'
                  % (kind, off, hex(base) if base is not None else '-', count, v_rate))
    out.sort(key=lambda t: t['string_ids_off'])
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('dex')
    ap.add_argument('-o', '--out', default=None)
    ap.add_argument('--quiet', action='store_true')
    a = ap.parse_args()
    tables = find_tables(a.dex, verbose=not a.quiet)
    sid = [t for t in tables if t['kind'] == 'string_ids']
    total = sum(t['count'] for t in sid)
    print('\n%d candidate tables (%d 可解 string_ids, %d 未解, %d type_ids),'
          ' 可解表项合计 %d, file=%s (%d bytes)'
          % (len(tables), len(sid), sum(1 for t in tables if t['kind'] == 'unresolved'),
             sum(1 for t in tables if t['kind'] == 'type_ids'), total,
             os.path.basename(a.dex), os.path.getsize(a.dex)))
    if a.out:
        with open(a.out, 'w', encoding='utf-8') as f:
            json.dump({'file': os.path.basename(a.dex), 'tables': tables,
                       'total_entries': total}, f, ensure_ascii=False, indent=2)
        print('written', a.out)


if __name__ == '__main__':
    sys.exit(main())