#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""lepao_client.py — 步道乐跑跑步链路客户端（dry-run 预览 / once 真发）

链路与字段全部按真机实证复刻：
  getSchoolInfo → beforeRunV260 → setRunZone → getTimestampV278 → getOssSts
  → OSS 直传轨迹 → stopRunV278[flag] → recordDetailV270（轮询到 status）

加密/签名/指纹头见 `protocol.py`；轨迹生成见 `track.py`；OSS 表单见 `oss.py`
（三者移植自私有仓 `ctbu-lepao`，LRL-1.0，声明保留）。

用法：
  python3 lepao_client.py --print-stats                 # 本地生成一条轨迹并打印统计
  python3 lepao_client.py --dry-run                     # 打印完整请求计划（默认）
  python3 lepao_client.py --once --uid U --token T --school-id S

环境变量：LEPAO_UID / LEPAO_TOKEN / LEPAO_SCHOOL_ID / LEPAO_STUDENT_NUM /
          LEPAO_PROXY / LEPAO_HOST / LEPAO_TERM_ID / LEPAO_ENGINE
"""
from __future__ import annotations

import argparse
import json
import os
import random
import time
from dataclasses import dataclass
from typing import Any

import oss as REC
import protocol
import track as TRK
from schools import registry

GATEWAYS = {
    'prod_api': 'https://api3.lptiyu.com/v3/api.php',
    'prod_web': 'https://api.lptiyu.com/v3/index.php',
    'prod_new': 'https://goapi.runmefit.cn/api',
    'oss': 'https://oss-cn-hangzhou.aliyuncs.com',
}
DEFAULT_HOST = 'api3.lptiyu.com'
APP_VERSION = '4.3.1'


class EP:
    SCHOOL_INFO = '/v3/api.php/WpLogin/getSchoolInfo'
    BEFORE_RUN = '/v3/api.php/Run2/beforeRunV260'
    SET_ZONE = '/v3/api.php/Run/setRunZone'
    TIMESTAMP = '/v3/api.php/Run/getTimestampV278'
    TERM_LIST = '/v3/api.php/WpRun/getTermList'
    TERM_RECORD = '/v3/api.php/WpRun/getTermRunRecord'
    OSS_STS = '/v3/api.php/WpIndex/getOssSts'
    STOP_RUN = '/v3/api.php/Run/stopRunV278'
    RECORD_DETAIL = '/v3/api.php/Run/recordDetailV270'


# ─────────────────────────── 统计（报数用） ───────────────────────────
@dataclass
class TrackPoint:
    t_ms: int
    lat: float
    lng: float
    speed: float = 0.0
    steps: int = 0


def haversine_m(a: TrackPoint, b: TrackPoint) -> float:
    return TRK.haversine_m(a.lat, a.lng, b.lat, b.lng)


def compute_stats(points: list[TrackPoint], anchor_ms: int | None = None) -> dict[str, Any]:
    """相邻点增量累加（不要用"起点→当前点"的累计距离再求和，会把每段重复计）。"""
    if len(points) < 2:
        return {'distance_m': 0.0, 'duration_s': 0.0, 'pace_s_per_km': 0.0, 'splits': []}
    dist = 0.0
    splits, seg_d, seg_t = [], 0.0, 0.0
    for prev, cur in zip(points, points[1:]):
        inc = haversine_m(prev, cur)
        dist += inc
        seg_d += inc
        seg_t += max(0.0, (cur.t_ms - prev.t_ms) / 1000.0)
        if seg_d >= 100.0:
            splits.append(round(seg_t, 1))
            seg_d = seg_t = 0.0
    dur = max(0.0, (points[-1].t_ms - (anchor_ms or points[0].t_ms)) / 1000.0)
    return {'distance_m': round(dist, 1), 'duration_s': round(dur, 1),
            'pace_s_per_km': round(dur / (dist / 1000.0), 1) if dist else 0.0,
            'splits': splits}


def track_to_points(track: list[dict], start_ms: int, server_anchor: int | None = None) -> list[TrackPoint]:
    """把 track 的 a/o/s 转成 TrackPoint（时间按 s 积分，锚在 start_ms）。"""
    pts, t = [], 0.0
    for i, p in enumerate(track):
        pts.append(TrackPoint(t_ms=start_ms + int(t * 1000), lat=p['a'], lng=p['o'],
                              speed=p.get('s', 0.0)))
        if i + 1 < len(track):
            d = TRK.haversine_m(p['a'], p['o'], track[i + 1]['a'], track[i + 1]['o'])
            t += d / max(0.5, p.get('s') or TRK.DT)
    return pts


# ─────────────────────────── 信封（对照用） ───────────────────────────
class Envelope:
    def __init__(self, uid='', token='', school_id='', student_num='', card_id='',
                 term_id=0, course_id=0, class_id=0):
        self.base = {'uid': str(uid), 'token': token, 'school_id': str(school_id),
                     'term_id': term_id, 'course_id': course_id, 'class_id': class_id,
                     'student_num': student_num, 'card_id': card_id or student_num}

    def payload(self, biz: dict | None = None) -> dict:
        p = dict(self.base)
        p.update({'timestamp': int(time.time()), 'version': 1,
                  'nonce': protocol.random6(), 'ostype': protocol.OSTYPE_WX})
        p.update(biz or {})
        p['sign'] = protocol.sign_md5(p)
        return p

    def build(self, biz: dict | None = None) -> dict:
        return {'ostype': protocol.OSTYPE_WX,
                'data': protocol.encrypt_data(json.dumps(self.payload(biz), ensure_ascii=False))}


# ─────────────────────────── 客户端 ───────────────────────────
class LepaoClient:
    def __init__(self, host=DEFAULT_HOST, uid='', token='', school_id='', student_num='',
                 term_id=0, dry_run=True, proxy=None, pace=0.0, engine='template',
                 distance_km=None, seed=None, referer=''):
        self.host, self.dry_run, self.engine = host, dry_run, engine
        self.distance_km, self.seed = distance_km, seed
        self.rnd = random.Random(seed)
        self.env = Envelope(uid=uid, token=token, school_id=school_id,
                            student_num=student_num, term_id=term_id)
        self.term_id = term_id
        self.v3 = None
        if not dry_run:
            self.v3 = protocol.V3Client(uid=uid, token=token, school_id=school_id,
                                        student_num=student_num, term_id=term_id,
                                        host=host, proxy=proxy, pace=pace,
                                        referer=referer)
        self.plan: list[dict] = []

    # ── 单次调用（dry-run 只记录计划）
    def call(self, path: str, biz: dict | None = None, flag: bool = False) -> dict:
        self.plan.append({'path': path, 'biz_keys': sorted((biz or {})), 'flag': flag})
        if self.dry_run:
            print('[dry-run]', path, json.dumps({'biz_keys': sorted((biz or {})),
                                                 'flag': flag}, ensure_ascii=False))
            return {}
        r = self.v3.post(path, biz or {}, flag=flag)
        if r.get('status') == 101:
            raise SystemExit(f'token 失效（101）: {path}')
        return r

    # ── 跑前：跑区/打卡点/时间规则
    def before(self) -> dict:
        cfg = self.call(EP.BEFORE_RUN)
        if cfg:
            return self._parse_cfg(cfg)
        # dry-run：用一圈假锚点，让轨迹/log_data 在本地也长出来
        return {'points': demo_points(), 'zone': 'ZONE_PLACEHOLDER', 'min_d': 2.0, 'max_d': 10.0}

    @staticmethod
    def _parse_cfg(cfg: dict) -> dict:
        info = (cfg.get('run_line_info') or {}) if isinstance(cfg, dict) else {}
        raw = info.get('point_list') or []
        points = []
        for p in raw:
            jw = p.get('jingwei') or ''
            if ',' not in jw:
                continue
            lat, lng = TRK.parse_jingwei(jw)
            points.append({'point_id': p.get('point_id') or p.get('id'),
                           'latitude': lat, 'longtitude': lng})
        rule = (cfg.get('time_rule_arr') or [{}])[0] if isinstance(cfg, dict) else {}
        return {'points': points, 'zone': str(cfg.get('run_zone_id') or 'ZONE_PLACEHOLDER'),
                'min_d': float(rule.get('min_distance') or 2.0),
                'max_d': float(rule.get('max_distance') or 10.0)}

    # ── 轨迹
    def build_track(self, points: list[dict]) -> tuple[list[dict], dict]:
        cps = [(p['latitude'], p['longtitude'], str(p['point_id'])) for p in points]
        if self.engine == 'math' and cps:
            target = (self.distance_km or 3.0) * 1000.0
            tr, cross, used, dist = TRK.math_track(cps, target, self.rnd)
            return tr, {'engine': 'math', 'used_s': used, 'path_m': dist * 1000,
                        'checkins': len(cross)}
        gen = TRK.TemplateGenerator(points or None, distance_km=self.distance_km,
                                    seed=self.seed)
        tr, meta = gen.generate(return_meta=True)
        meta['engine'] = 'template'
        meta['used_s'] = TRK.tpl_used_seconds(tr, rnd=self.rnd)
        return tr, meta

    # ── 完整一次跑
    def run(self) -> dict:
        self.call(EP.SCHOOL_INFO)
        zone = self.before()
        self.call(EP.SET_ZONE, {'run_zone_id': zone['zone']})
        srv = self.call(EP.TIMESTAMP)
        anchor = int(srv.get('timestamp') or time.time() * 1000)
        if anchor < 10 ** 12:
            anchor *= 1000

        tr, meta = self.build_track(zone['points'])
        dist_km = round(sum(TRK.haversine_m(a['a'], a['o'], b['a'], b['o'])
                            for a, b in zip(tr, tr[1:])) / 1000.0, 2)
        used = int(meta['used_s'])
        end_t = int(anchor / 1000) - self.rnd.randint(15, 75)
        start_t = end_t - used
        log_rows = TRK.build_log_data_template(tr, zone['points'], start_t, end_t, self.rnd)
        steps = TRK.build_step_info(used, self.rnd)
        txt = protocol.encrypt_data(json.dumps(tr, ensure_ascii=False, separators=(',', ':')))
        now_ms, record_file, fname = REC.make_record_file(self.rnd)

        print(f"[track] engine={meta['engine']} 点={len(tr)} 距离={dist_km}km "
              f"用时={used}s 打卡={len(log_rows)} 记录={record_file}")

        sts = self.call(EP.OSS_STS)
        if not self.dry_run:
            if not (sts or {}).get('AccessKeySecret'):
                raise SystemExit(f'getOssSts 未返回 AccessKeySecret: {sts}')
            status, body = REC.upload_to_oss(txt, sts, now_ms, record_file, self.rnd)
            print('[oss]', status, (body or '')[:120])
            if status not in (200, 203, 204):
                raise SystemExit(f'OSS 直传失败 {status}')

        biz = {
            'term_id': self.term_id or 1, 'game_id': zone['zone'],
            'start_time': start_t, 'end_time': end_t, 'distance': dist_km,
            'record_img': '', 'log_data': json.dumps(log_rows, ensure_ascii=False),
            'file_img': '', 'is_running_area_valid': 1,
            'mobileDeviceId': 1, 'mobileModel': 1, 'mobileOsVersion': 1,
            'step_info': json.dumps(steps), 'step_num': sum(steps['list']),
            'used_time': used, 'record_file': record_file,
        }
        resp = self.call(EP.STOP_RUN, biz, flag=True)
        rid = str((resp or {}).get('record_id') or 'RECORD_ID_PLACEHOLDER')
        detail = {}
        if self.dry_run:
            self.call(EP.RECORD_DETAIL, {'record_id': rid})
        for attempt in range(3):
            if self.dry_run:
                break
            detail = self.call(EP.RECORD_DETAIL, {'record_id': rid})
            st = (detail or {}).get('status')
            print(f'[detail {attempt + 1}] status={st} distance={(detail or {}).get("distance")}')
            if str(st) == '1':
                break
            time.sleep(5)
        return {'zone': zone, 'track_meta': meta, 'distance_km': dist_km,
                'used_s': used, 'record_id': rid, 'stop': resp, 'detail': detail}


def demo_points(n=6) -> list[dict]:
    """无账号时沿模板路径按里程取点（2%~98%），让打卡序号在 log_data 里自然铺开。"""
    with open(TRK.TEMPLATE_FILE, encoding='utf-8') as f:
        tpl = json.load(f)
    cum = [0.0]
    for a_, b_ in zip(tpl, tpl[1:]):
        cum.append(cum[-1] + TRK.haversine_m(a_['a'], a_['o'], b_['a'], b_['o']))
    out = []
    for i in range(n):
        want = cum[-1] * (0.02 + 0.96 * i / max(1, n - 1)) if n > 1 else cum[-1] * 0.5
        k = min(range(len(cum)), key=lambda j: abs(cum[j] - want))
        out.append({'point_id': 2000 + k, 'latitude': tpl[k]['a'], 'longtitude': tpl[k]['o']})
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description='步道乐跑跑步链路（默认 dry-run）')
    ap.add_argument('--dry-run', action='store_true', default=True)
    ap.add_argument('--once', action='store_true', help='真实发一次完整链路')
    ap.add_argument('--print-stats', action='store_true', help='本地生成轨迹并打印统计')
    ap.add_argument('--engine', default=os.environ.get('LEPAO_ENGINE', 'template'),
                    choices=['template', 'math'])
    ap.add_argument('--distance-km', type=float, default=0.0)
    ap.add_argument('--seed', type=int, default=None)
    ap.add_argument('--gateway', default='prod_api', choices=list(GATEWAYS))
    ap.add_argument('--host', default=os.environ.get('LEPAO_HOST', DEFAULT_HOST))
    ap.add_argument('--uid', default=os.environ.get('LEPAO_UID', ''))
    ap.add_argument('--token', default=os.environ.get('LEPAO_TOKEN', ''))
    ap.add_argument('--school-id', default=os.environ.get('LEPAO_SCHOOL_ID', ''))
    ap.add_argument('--student-num', default=os.environ.get('LEPAO_STUDENT_NUM', ''))
    ap.add_argument('--term-id', type=int, default=int(os.environ.get('LEPAO_TERM_ID', 0) or 0))
    ap.add_argument('--pace', type=float, default=0.0)
    ap.add_argument('--school', default=os.environ.get('LEPAO_SCHOOL', ''),
                    help='学校档案 slug（client/schools.json），如 hbsm / ctbu')
    a = ap.parse_args()

    # 学校档案：--school 提供 host / school_id / Referer / 默认跑量 的一组默认值，
    # 命令行显式给了参数就以参数为准（便于临时试别的校区）。
    prof = None
    if a.school:
        try:
            prof = registry.resolve(a.school)
            print(f"[school] {prof.name} id={prof.school_id} host={prof.host}")
        except KeyError as e:
            raise SystemExit(str(e))
    host = a.host if a.host != DEFAULT_HOST else (prof.host if prof else a.host)
    school_id = a.school_id or (str(prof.school_id) if prof and prof.school_id else '')
    referer = prof.referer if prof else ''
    if prof and not a.distance_km:
        a.distance_km = prof.distance_km

    cli = LepaoClient(host=host, uid=a.uid, token=a.token, school_id=school_id,
                      student_num=a.student_num, term_id=a.term_id,
                      dry_run=not a.once, pace=a.pace, engine=a.engine,
                      distance_km=(a.distance_km or None), seed=a.seed, referer=referer)

    if a.print_stats:
        tr, meta = cli.build_track(demo_points())
        pts = track_to_points(tr, int(time.time() * 1000))
        st = compute_stats(pts)
        print(json.dumps({'engine': meta['engine'], 'points': len(tr),
                          'used_s': meta['used_s'], 'path_m': meta.get('path_m'),
                          'stats': st}, ensure_ascii=False, indent=2)[:1200])
        return 0

    if a.once and not (a.uid and a.token and a.school_id):
        raise SystemExit('--once 需要 uid/token/school_id（参数或 LEPAO_* 环境变量）')

    out = cli.run()
    print(f"\n{len(cli.plan)} 个调用" + ('（dry-run，未发出请求）' if cli.dry_run else '（已真实发送）'))
    if not cli.dry_run:
        print(json.dumps({'record_id': out['record_id'], 'detail': out['detail']},
                         ensure_ascii=False)[:1500])
    return 0


if __name__ == '__main__':
    raise SystemExit(main())