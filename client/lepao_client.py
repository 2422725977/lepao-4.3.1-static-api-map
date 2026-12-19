#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""lepao_client.py — 步道乐跑跑步链路客户端（可 dry-run，可单次真发）

加密/签名的真实实现来自私有仓库 `ctbu-lepao`（真机抓包逐字节验证），已抽成
[client/protocol.py](protocol.py)；本文件负责**链路编排 + 轨迹统计 + 网关选择**。

两种模式：
  --dry-run   只打印请求计划（默认）
  --once      真实调用一次完整链路（需要 uid/token/school_id，见 --help）

环境变量：LEPAO_UID / LEPAO_TOKEN / LEPAO_SCHOOL_ID / LEPAO_STUDENT_NUM /
          LEPAO_PROXY / LEPAO_HOST，以及 protocol.py 里的三个密钥变量。
"""
from __future__ import annotations

import argparse
import json
import math
import os
import time
import uuid
from dataclasses import dataclass, field
from typing import Any

import protocol

# ───────────────────────────── 网关 ─────────────────────────────
GATEWAYS = {
    'prod_api': 'https://api2.lptiyu.com/v3/api.php',        # 小程序/协议主网关
    'prod_web': 'https://api.lptiyu.com/v3/index.php',       # WEB 侧路由
    'prod_new': 'https://goapi.runmefit.cn/api',             # 新版网关（APK 4.3.1 在用）
    'oss': 'https://oss-cn-hangzhou.aliyuncs.com',
}
DEFAULT_HOST = 'api2.lptiyu.com'          # 小程序协议实证口径

APP_VERSION = '4.3.1'
OSTYPE_WX = protocol.OSTYPE_WX


# ───────────────────────────── 接口 ─────────────────────────────
class EP:
    """路径均为真机实测（与 APK 4.3.1 的字符串表同名同形）。"""
    SCHOOL_INFO = '/v3/api.php/WpLogin/getSchoolInfo'      # 凭证校验，101 = token 失效
    BEFORE_RUN = '/v3/api.php/Run2/beforeRunV260'          # 开跑：跑区/打卡点/时间规则
    SET_ZONE = '/v3/api.php/Run/setRunZone'
    TIMESTAMP = '/v3/api.php/Run/getTimestampV278'
    TERM_LIST = '/v3/api.php/WpRun/getTermList'
    TERM_RECORD = '/v3/api.php/WpRun/getTermRunRecord'
    OSS_STS = '/v3/api.php/WpIndex/getOssSts'              # STS 临时凭证（不是 policy）
    STOP_RUN = '/v3/api.php/Run/stopRunV278'               # 带 flag 头
    RECORD_DETAIL = '/v3/api.php/Run/recordDetailV270'      # 权威 status
    LOGIN_BY_CODE = '/v3/api.php/WpLogin/loginByCode'       # 带 flag 头


# ───────────────────────────── 信封 ─────────────────────────────
class Envelope:
    """p = 公共参数 + 业务参数 + timestamp/version/nonce/ostype，p['sign'] = md5；
    线上体是 ostype=5&data=AES(json(p))。"""

    def __init__(self, uid='', token='', school_id='', student_num='', card_id='',
                 term_id=0, course_id=0, class_id=0):
        self.base = {
            'uid': str(uid), 'token': token, 'school_id': str(school_id),
            'term_id': term_id, 'course_id': course_id, 'class_id': class_id,
            'student_num': student_num, 'card_id': card_id or student_num,
        }

    def payload(self, biz: dict[str, Any] | None = None) -> dict[str, Any]:
        p = dict(self.base)
        p.update({'timestamp': int(time.time()), 'version': 1,
                  'nonce': protocol.random6(), 'ostype': OSTYPE_WX})
        if biz:
            p.update(biz)
        p['sign'] = protocol.sign_md5(p)
        return p

    def encrypt(self, payload: dict[str, Any]) -> str:
        return protocol.encrypt_data(json.dumps(payload, ensure_ascii=False))

    def sign(self, payload: dict[str, Any]) -> str:
        return protocol.sign_md5(payload)

    def build(self, payload: dict[str, Any] | None = None) -> dict[str, Any]:
        p = self.payload(payload)
        return {'ostype': OSTYPE_WX, 'data': self.encrypt(p)}


# ─────────────────────────── 轨迹与统计 ───────────────────────────
@dataclass
class TrackPoint:
    t_ms: int
    lat: float
    lng: float
    speed: float = 0.0
    steps: int = 0
    accuracy: float = 0.0
    altitude: float = 0.0


def haversine_m(a: TrackPoint, b: TrackPoint) -> float:
    """两点球面距离（米）。"""
    r = 6371000.0
    p1, p2 = math.radians(a.lat), math.radians(b.lat)
    dp = p2 - p1
    dl = math.radians(b.lng - a.lng)
    h = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(h))


@dataclass
class TrackStats:
    distance_m: float = 0.0
    duration_s: float = 0.0
    pace_s_per_km: float = 0.0
    splits_100m: list[float] = field(default_factory=list)

    def as_payload(self, record_id: str, oss_key: str, sport_type: int = 1) -> dict[str, Any]:
        return {
            'record_id': record_id,
            'sport_type': sport_type,
            'distance': round(self.distance_m, 2),
            'duration': int(self.duration_s),
            'pace': round(self.pace_s_per_km, 2),
            'splits': [round(x, 2) for x in self.splits_100m],
            'oss_key': oss_key,
            'startTime': 0,   # 由 getTimestampV278 的服务端基准填充
            'endTime': 0,
        }


def compute_stats(points: list[TrackPoint], server_anchor_ms: int | None = None) -> TrackStats:
    """按 100m 分段统计配速。距离必须用**相邻点的增量**累加，
    用"分段起点→当前点"的累计距离去求和会把每段重复计（750m 会算成 15.2km）。"""
    st = TrackStats()
    if len(points) < 2:
        return st
    prev = points[0]
    seg_dist = seg_time = 0.0
    for cur in points[1:]:
        inc = haversine_m(prev, cur)
        st.distance_m += inc
        seg_dist += inc
        seg_time += max(0.0, (cur.t_ms - prev.t_ms) / 1000.0)
        if seg_dist >= 100.0:
            st.splits_100m.append(seg_time)
            seg_dist = seg_time = 0.0
        prev = cur
    t0 = server_anchor_ms if server_anchor_ms is not None else points[0].t_ms
    st.duration_s = max(0.0, (points[-1].t_ms - t0) / 1000.0)
    if st.distance_m > 0:
        st.pace_s_per_km = st.duration_s / (st.distance_m / 1000.0)
    return st


# ─────────────────────────── 客户端 ───────────────────────────
class LepaoClient:
    def __init__(self, host: str = DEFAULT_HOST, uid='', token='', school_id='',
                 student_num='', dry_run: bool = True, proxy: str | None = None,
                 pace: float = 0.0):
        self.host = host
        self.dry_run = dry_run
        self.env = Envelope(uid=uid, token=token, school_id=school_id,
                            student_num=student_num)
        self.v3 = None if dry_run else protocol.V3Client(
            uid=uid, token=token, school_id=school_id, student_num=student_num,
            host=host, proxy=proxy, pace=pace)
        self.calls: list[dict[str, Any]] = []

    def call(self, path: str, payload: dict[str, Any] | None = None,
             flag: bool = False) -> dict[str, Any]:
        plan = {'path': path, 'payload_keys': sorted((payload or {})),
                'wire': {'ostype': OSTYPE_WX, 'data': 'AES(json(p))→b64'}, 'flag': flag}
        self.calls.append(plan)
        if self.dry_run:
            print('[dry-run]', path, json.dumps(plan, ensure_ascii=False))
            return {'ok': True, 'dry_run': True}
        r = self.v3.post(path, payload or {}, flag=flag)
        if r.get('status') == 101 or r.get('code') == 101:
            raise SystemExit(f'token 失效（101）: {path}')
        return r

    def run_session(self, points: list[TrackPoint]) -> dict[str, Any]:
        """一次完整链路（顺序即真机顺序）。"""
        school = self.call(EP.SCHOOL_INFO, {})
        before = self.call(EP.BEFORE_RUN, {})
        zone = before.get('run_zone_id') or before.get('zone_id') or 'ZONE_ID_PLACEHOLDER'
        self.call(EP.SET_ZONE, {'run_zone_id': str(zone)})
        ts = self.call(EP.TIMESTAMP, {})
        anchor = int(ts.get('timestamp', time.time() * 1000))
        if anchor < 10 ** 12:          # 秒 → 毫秒
            anchor *= 1000
        sts = self.call(EP.OSS_STS, {})
        oss_key = f'track/{uuid.uuid4().hex}.json'   # TODO: 由 STS 的 prefix 决定
        stats = compute_stats(points, anchor)
        record_id = str(before.get('record_id') or 'RECORD_ID_PLACEHOLDER')
        stop = self.call(EP.STOP_RUN, stats.as_payload(record_id, oss_key), flag=True)
        detail = self.call(EP.RECORD_DETAIL, {'record_id': record_id})
        return {'school': school, 'before': before, 'sts': sts, 'stop': stop,
                'detail': detail, 'stats': stats, 'record_id': record_id}


def demo_track(n: int = 300, step_m: float = 2.5) -> list[TrackPoint]:
    """造一条匀速轨迹（仅用于展示统计口径）。"""
    t0 = int(time.time() * 1000)
    lat, lng = 30.0, 120.0
    pts = []
    dlat = step_m / 111320.0
    for i in range(n):
        pts.append(TrackPoint(t_ms=t0 + i * 1000, lat=lat + i * dlat, lng=lng,
                              speed=step_m, steps=i * 3, accuracy=5.0, altitude=20.0))
    return pts


def main() -> int:
    ap = argparse.ArgumentParser(description='步道乐跑跑步链路（默认 dry-run）')
    ap.add_argument('--dry-run', action='store_true', default=True)
    ap.add_argument('--once', action='store_true', help='真实发一次完整链路')
    ap.add_argument('--print-stats', action='store_true')
    ap.add_argument('--gateway', default='prod_api', choices=list(GATEWAYS))
    ap.add_argument('--host', default=os.environ.get('LEPAO_HOST', DEFAULT_HOST))
    ap.add_argument('--uid', default=os.environ.get('LEPAO_UID', ''))
    ap.add_argument('--token', default=os.environ.get('LEPAO_TOKEN', ''))
    ap.add_argument('--school-id', default=os.environ.get('LEPAO_SCHOOL_ID', ''))
    ap.add_argument('--student-num', default=os.environ.get('LEPAO_STUDENT_NUM', ''))
    ap.add_argument('--pace', type=float, default=0.0, help='请求间隔秒')
    a = ap.parse_args()

    pts = demo_track()
    st = compute_stats(pts)
    if a.print_stats:
        print(json.dumps({'distance_m': round(st.distance_m, 1),
                          'duration_s': st.duration_s,
                          'pace_s_per_km': round(st.pace_s_per_km, 1),
                          'splits': len(st.splits_100m)}, ensure_ascii=False, indent=2))

    dry = not a.once
    if a.once and not (a.uid and a.token and a.school_id):
        raise SystemExit('--once 需要 uid/token/school_id（参数或 LEPAO_* 环境变量）')

    cli = LepaoClient(host=a.host, uid=a.uid, token=a.token, school_id=a.school_id,
                      student_num=a.student_num, dry_run=dry, pace=a.pace)
    out = cli.run_session(pts)
    print(f'\n{len(cli.calls)} 个调用' + ('（dry-run，未发出请求）' if dry else '（已真实发送）'))
    if not dry:
        print(json.dumps({'record_id': out['record_id'],
                          'stop': out['stop'], 'detail': out['detail']},
                         ensure_ascii=False)[:2000])
    return 0


if __name__ == '__main__':
    raise SystemExit(main())