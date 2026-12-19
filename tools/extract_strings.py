#!/usr/bin/env python3
"""extract_strings.py — 从融合 dex 里导出字符串、接口、URL、中文文案、类描述符。

## 两条通道（结果里 `source` 字段标明来源）

1. `ids` — 第一个 dex 体的 `string_ids` 可以线性寻址：按 DEX 规范
   `uleb128(utf16_len) + MUTF-8 + 0x00` 逐条精确解析（57,678/59,825 = 96.4%）。
2. `data` — 其余 6 个股的偏移被打散，偏移表不可用；但 `string_data` 本体是明文，
   于是做**结构扫描**：找 `uleb128(L) + bytes + 0x00`，并要求
   `L == UTF-16 码元数`（这才是 DEX 的长度语义，中文串一个字符算 1 而字节占 3，
   不做这个校验会把所有中文串漏掉）。

两条通道合计取到 36 万余条字符串，与 7 张 `string_ids` 表项数（366,658）吻合，
反证 7 个 dex 体都在、字符串池完整保留。

用法:
    python3 extract_strings.py /tmp/classes.dex --out ../data
"""
import argparse
import csv
import json
import os
import re
import struct
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from locate_dex_tables import find_tables, parse_string  # noqa: E402

RE_ENDPOINT = re.compile(r'^([A-Z][A-Za-z0-9]{1,20})/([a-z][A-Za-z0-9_]{1,45}(?:V\d{2,3})?)$')
RE_URL = re.compile(r'https?://[\x21-\x7e]{4,200}')
RE_CLASS = re.compile(r'L[a-zA-Z][A-Za-z0-9_/$]{2,180};')
RE_ZH = re.compile(r'[\u4e00-\u9fff]')
# 第三方 SDK 的类路径串（穿山甲动态加载），不是业务接口
THIRD_PARTY_MODULES = {'Zeus'}
PARAM_KEYS = ['sport_type', 'distance', 'pace', 'steps', 'step_num', 'lat', 'lng',
              'latitude', 'longitude', 'points', 'track', 'path', 'gyroscope',
              'imei', 'ostype', 'app_version', 'device_id', 'timestamp', 'record_id',
              'school_id', 'term_id', 'zone_id', 'is_valid', 'speed', 'altitude',
              'accuracy', 'battery', 'sensor', 'student_id', 'token', 'sign', 'md5',
              'iv', 'loggedRegions', 'run_type', 'point_id', 'startTime', 'endTime']


def ids_channel(buf, table, limit):
    """通道 1：按 string_ids 精确解析。"""
    out = []
    off, count, base = table['string_ids_off'], table['count'], table['dex_base']
    for i in range(count):
        v = struct.unpack_from('<I', buf, off + 4 * i)[0]
        s = parse_string(buf, v + base, limit)
        if s:
            out.append(s)
    return out


def data_channel(buf):
    """通道 2：string_data 结构扫描（uleb UTF-16 长度 + MUTF-8 + NUL）。"""
    out = []
    n = len(buf)
    i = 1
    while i < n - 1:
        b = buf[i - 1]
        if 1 <= b < 0x80:
            L = b
        elif i >= 2 and (buf[i - 2] & 0x80) and (buf[i - 1] & 0x80) == 0:
            L = ((buf[i - 2] & 0x7f) << 7) | buf[i - 1]
        else:
            i += 1
            continue
        if not 2 <= L <= 400:
            i += 1
            continue
        j = buf.find(b'\x00', i, i + 1200)
        if j < 0:
            i += 1
            continue
        raw = buf[i:j]
        if not raw or any(c < 0x20 for c in raw):
            i += 1
            continue
        try:
            s = raw.decode('utf-8', 'strict')
        except UnicodeDecodeError:
            i += 1
            continue
        if sum(2 if ord(ch) > 0xffff else 1 for ch in s) != L:
            i += 1
            continue
        out.append(s)
        i = j + 1
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('dex')
    ap.add_argument('--out', default='data')
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)

    buf = open(a.dex, 'rb').read()
    limit = len(buf)
    tables = find_tables(a.dex, verbose=False)

    precise = []
    for t in tables:
        if t['parse_rate'] >= 0.9:
            precise += ids_channel(buf, t, limit)
    scanned = data_channel(buf)

    # 合并去重（保留更强的来源标记）
    merged = {}
    for s in scanned:
        merged.setdefault(s, 'data')
    for s in precise:
        merged[s] = 'ids'
    all_strings = list(merged.items())

    endpoints = []
    for s, src in all_strings:
        m = RE_ENDPOINT.match(s)
        if not m:
            continue
        endpoints.append({'module': m.group(1), 'action': m.group(2), 'path': s,
                          'source': src,
                          'third_party': m.group(1) in THIRD_PARTY_MODULES})

    biz = [e for e in endpoints if not e['third_party']]
    nonbiz = [e for e in endpoints if e['third_party']]

    urls = sorted({s for s, _ in all_strings if RE_URL.fullmatch(s)})
    classes = sorted({s for s, _ in all_strings if RE_CLASS.fullmatch(s)})
    zh = sorted({s for s, _ in all_strings if RE_ZH.search(s) and len(s) <= 200})
    param_hits = {k: sum(1 for s, _ in all_strings if s == k) for k in PARAM_KEYS}

    # 包构成：类描述符前两段路径的计数（com/byazt 这类）
    pkg = {}
    for c in classes:
        parts = c[1:].rstrip(';').split('/')
        if len(parts) >= 2:
            key = '/'.join(parts[:2])
            pkg[key] = pkg.get(key, 0) + 1
    pkg_top = sorted(pkg.items(), key=lambda kv: -kv[1])[:200]

    def dump(name, obj):
        with open(os.path.join(a.out, name), 'w', encoding='utf-8') as f:
            json.dump(obj, f, ensure_ascii=False, indent=1)

    with open(os.path.join(a.out, 'endpoints.csv'), 'w', newline='', encoding='utf-8') as f:
        w = csv.writer(f)
        w.writerow(['module', 'action', 'path', 'source', 'third_party'])
        for e in sorted(endpoints, key=lambda x: x['path']):
            w.writerow([e['module'], e['action'], e['path'], e['source'],
                        1 if e['third_party'] else 0])

    bymod = {}
    for e in biz:
        bymod.setdefault(e['module'], []).append(e['action'])
    for m in bymod:
        bymod[m].sort()

    dump('endpoints_by_module.json', bymod)
    dump('endpoints_business.json', sorted(biz, key=lambda x: x['path']))
    dump('non_business_matches.json', nonbiz)
    dump('urls.json', urls)
    dump('class_descriptors.json', classes)
    dump('zh_strings.json', zh)
    dump('param_key_evidence.json', param_hits)
    dump('package_inventory.json', pkg_top)
    dump('dex_tables.json', {'tables': tables,
                             'total_string_entries': sum(t['count'] for t in tables)})

    with open(os.path.join(a.out, 'modules_table.md'), 'w', encoding='utf-8') as f:
        f.write('| 模块 | 接口数 | 接口 |\n|---|---|---|\n')
        for m in sorted(bymod):
            f.write('| `%s` | %d | %s |\n'
                    % (m, len(bymod[m]), ', '.join('`%s`' % x for x in bymod[m])))

    stats = {
        'file': os.path.basename(a.dex),
        'bytes': limit,
        'candidate_tables': len(tables),
        'string_ids_tables': sum(1 for t in tables if t['kind'] == 'string_ids'),
        'string_ids_unresolved': sum(1 for t in tables if t['kind'] == 'unresolved'),
        'string_ids_entries': sum(t['count'] for t in tables if t['kind'] == 'string_ids'),
        'unresolved_entries': sum(t['count'] for t in tables if t['kind'] == 'unresolved'),
        'strings_from_ids': len(precise),
        'strings_from_data_scan': len(scanned),
        'strings_unique': len(all_strings),
        'endpoints_total': len(endpoints),
        'endpoints_business': len(biz),
        'modules_business': len(bymod),
        'endpoints_third_party': len(nonbiz),
        'urls': len(urls),
        'class_descriptors': len(classes),
        'zh_strings': len(zh),
    }
    dump('stats.json', stats)
    print(json.dumps(stats, indent=2, ensure_ascii=False))


if __name__ == '__main__':
    sys.exit(main())