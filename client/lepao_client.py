#!/usr/bin/env python3
"""lepao_client.py — 步道乐跑 4.3.1 跑步链路的客户端骨架（占位符版）

这个文件不是能直接跑的成品：加密/签名常量在壳的 VMP + native 层，静态拿不到
（见 ../docs/06-evidence.md 的 B1）。所以这里只固化**结构**：

  - 接口路径（来自本仓库 data/endpoints.csv，逐条对应样本里的字符串）
  - 请求信封的形状（data / sign / token / ostype / app_version ... 字段名有字符串证据）
  - 一次跑步的调用顺序（来自 docs/04-run-flow.md）
  - 轨迹点采样与 100m 分段配速的本地统计口径

留空的只有三处，都标了 TODO：
  1. envelope.encrypt / envelope.sign  —— 用什么 key/iv、怎么排序签名
  2. OSS 直传的凭据形态（policy 还是 STS）
  3. 响应字段名（stopRun / recordDetail 的真实 schema）

默认 ``--dry-run``：只打印将要发出的请求计划，不发起任何网络调用。
"""
from __future__ import annotations

import argparse
import json
import math
import time
import uuid
from dataclasses import dataclass, field
from typing import Any

# ───────────────────────────── 网关 ─────────────────────────────
# 全部来自 data/urls.json（样本内明文 URL），按用途分组
GATEWAYS = {
    'prod_api': 'https://api2.lptiyu.com/v3/api.php',        # 主业务网关
    'prod_web': 'https://api.lptiyu.com/v3/index.php',       # WEB 侧路由
    'prod_new': 'https://goapi.runmefit.cn/api',             # 新版网关
    'oss': 'https://oss-cn-hangzhou.aliyuncs.com',           # 轨迹直传
    'appeal_h5': 'https://lerun.lptiyu.com/index.php/user/appeal.html',
}

APP_VERSION = '4.3.0.299'   # 样本字符串里出现；manifest versionName 为 4.3.1
OSTYPE_ANDROID = 5          # TODO(B1): 需真机确认


# ─────────────────────────── 接口（跑步面） ───────────────────────────
class EP:
    """接口路径。字符串即 URL 末两段：<gateway>/<module>/<action>。"""
    # 登录
    QUICK_LOGIN = 'Login/quickLoginV339'
    GET_CODE = 'Login/getCodeV300'
    SLIP_CODE = 'Run2/checkSlipCode'
    # 开跑
    BEFORE_RUN = 'Run2/beforeRunV260'
    CHECK_DEVICE = 'Run2/checkUserDeviceV278'
    DEVICE_INFO = 'Run2/getDeviceCheckInfo'
    SIM_VERIFY = 'Run2/simVerify'
    TIMESTAMP = 'Run/getTimestampV278'
    SET_ZONE = 'Run/setRunZone'
    VENA_POINT = 'Run2/getStudentVenaPoint'
    APPLY_FREE = 'Running/applyFreeRun'
    # 跑中
    UPLOAD_RECORD = 'Run/uploadRunRecord'
    LOCATION_RECORD = 'Run/setRunLocationRecord'
    GYRO = 'Run2/gyroscope'
    CAPTURE_STATUS = 'Run2/getCaptureStatus'
    SIGNIN = 'Signin/signin'
    OSS_SIGN = 'Report/getOssSign'
    # 收尾
    STOP_RUN = 'Run/stopRunV278'
    STOP_FREE = 'Run/stopFreeRunV220'
    # 结果
    RECORD_DETAIL = 'Run/recordDetailV270'
    RUN_SCORE = 'Run/runScore'
    TERM_SCORE = 'RunStat/getMyTermScore'
    ALL_RECORD = 'Run2/allRecordList'
    COMPLAIN = 'Run/addRunComplain'


# ─────────────────────────── 信封 ───────────────────────────
@dataclass
class Envelope:
    """请求信封。字段名来自字符串表（token/sign/md5/iv/ostype/app_version/timestamp）。

    TODO(B1): 真实算法需要真机 hook 才能定稿。当前只演示形状。
    """
    token: str = ''
    device_id: str = 'DEVICE_ID_PLACEHOLDER'
    app_version: str = APP_VERSION

    def build(self, payload: dict[str, Any]) -> dict[str, Any]:
        body = {
            'data': self.encrypt(payload),
            'ostype': OSTYPE_ANDROID,
            'app_version': self.app_version,
            'device_id': self.device_id,
            'timestamp': int(time.time() * 1000),
            'token': self.token,
        }
        body['sign'] = self.sign(body)
        return body

    def encrypt(self, payload: dict[str, Any]) -> str:
        """TODO(B1): AES-128-CBC/PKCS7 + Base64（外部参考）。

        key/iv 由壳在运行时解出，静态不可得。这里的返回值只是占位。
        """
        return 'BASE64_OF_AES_CBC(JSON(payload))'

    def sign(self, body: dict[str, Any]) -> str:
        """TODO(B1): 参数按键名排序拼接后取摘要（外部参考：MD5）。"""
        return 'HEX_DIGEST_OF_SORTED_KV(body without sign)'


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
        """提交给 Run/stopRunV278 的概要。字段名有字符串证据（见 param_key_evidence.json）。"""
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
    """按 100m 分段统计配速（口径来自文案「分段100m配速 s」）。

    距离必须用**相邻点的增量**累加；用"分段起点到当前点"的累计距离去求和会把每一段
    重复计一遍（本文件早期版本就踩过，750m 被算成 15.2km）。
    """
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
    def __init__(self, gateway: str = GATEWAYS['prod_api'], token: str = '',
                 dry_run: bool = True):
        self.gateway = gateway.rstrip('/')
        self.env = Envelope(token=token)
        self.dry_run = dry_run
        self.calls: list[dict[str, Any]] = []

    def call(self, endpoint: str, payload: dict[str, Any] | None = None) -> dict[str, Any]:
        url = f'{self.gateway}/{endpoint}'
        body = self.env.build(payload or {})
        plan = {'url': url, 'envelope_keys': sorted(body), 'payload_keys': sorted(payload or {})}
        self.calls.append(plan)
        if self.dry_run:
            print('[dry-run]', endpoint, json.dumps(plan, ensure_ascii=False))
            return {'ok': True, 'dry_run': True}
        raise SystemExit('真实发送未实现：需要 TODO(B1) 的加密/签名常量与合法账号环境')

    # ── 一次跑步的完整调用顺序（docs/04-run-flow.md 的可执行版）
    def run_session(self, points: list[TrackPoint]) -> dict[str, Any]:
        self.call(EP.QUICK_LOGIN, {'code': 'PLACEHOLDER'})
        before = self.call(EP.BEFORE_RUN, {})
        self.call(EP.CHECK_DEVICE, {'device_id': self.env.device_id})
        self.call(EP.DEVICE_INFO, {})
        self.call(EP.SIM_VERIFY, {})
        ts = self.call(EP.TIMESTAMP, {})
        anchor = ts.get('timestamp_ms', int(time.time() * 1000))
        self.call(EP.SET_ZONE, {'zone_id': 'ZONE_ID_PLACEHOLDER'})
        self.call(EP.VENA_POINT, {})
        self.call(EP.UPLOAD_RECORD, {'points': len(points)})
        self.call(EP.GYRO, {'samples': len(points)})
        sign = self.call(EP.OSS_SIGN, {'module': 'Run'})
        oss_key = f"track/{uuid.uuid4().hex}.json"        # TODO(B3): 由 OSS 响应决定路径
        stats = compute_stats(points, anchor)
        stop = self.call(EP.STOP_RUN, stats.as_payload('RECORD_ID_PLACEHOLDER', oss_key))
        detail = self.call(EP.RECORD_DETAIL, {'record_id': 'RECORD_ID_PLACEHOLDER'})
        self.call(EP.TERM_SCORE, {})
        return {'before': before, 'oss_sign': sign, 'stop': stop, 'detail': detail,
                'stats': stats, 'record_id': before.get('record_id')}


def demo_track(n: int = 300, step_m: float = 2.5) -> list[TrackPoint]:
    """造一条匀速轨迹（仅用于展示统计口径，不是要提交的数据）。"""
    t0 = int(time.time() * 1000)
    lat, lng = 30.0, 120.0
    pts = []
    dlat = step_m / 111320.0
    for i in range(n):
        pts.append(TrackPoint(t_ms=t0 + i * 1000, lat=lat + i * dlat, lng=lng,
                              speed=step_m, steps=i * 3, accuracy=5.0, altitude=20.0))
    return pts


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument('--dry-run', action='store_true', default=True)
    ap.add_argument('--print-stats', action='store_true')
    ap.add_argument('--gateway', default='prod_api', choices=list(GATEWAYS))
    a = ap.parse_args()

    pts = demo_track()
    st = compute_stats(pts)
    if a.print_stats:
        print(json.dumps({'distance_m': round(st.distance_m, 1),
                          'duration_s': st.duration_s,
                          'pace_s_per_km': round(st.pace_s_per_km, 1),
                          'splits': len(st.splits_100m)}, ensure_ascii=False, indent=2))

    cli = LepaoClient(GATEWAYS[a.gateway], token='TOKEN_PLACEHOLDER', dry_run=a.dry_run)
    cli.run_session(pts)
    print(f'\n{len(cli.calls)} 个调用（全部 dry-run，没有发出任何请求）')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())