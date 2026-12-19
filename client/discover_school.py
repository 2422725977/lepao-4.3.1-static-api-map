#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""discover_school.py —— 用真实账号「认领」学校的 school_id

平台把 school_id 当作学校主键：登录、跑区、成绩全挂它。所以只要拿到「学号+密码」，
就能把 id 扫出来，再把结果写进 schools.json —— 这是适配「更多学校」的通用办法，
不需要知道对方学校的任何内部编号。

原理：H5 登录（学号+密码+验证码）在校验密码前先查 school_id + student_num 是否匹配，
      只有正确的 school_id 才会返回 status=1；错的统一回「学号或密码输入有误」。

用法:
  python3 client/discover_school.py --student 2023xxxx --password '****'
  python3 client/discover_school.py --student ... --password ... --ids 1-2000 --workers 3
  python3 client/discover_school.py --student ... --password ... --name 湖北商贸学院 --slug hbsm

注意：
  * 每个候选要过验证码，所以扫描有成本（实测 ~0.4s/次，2000 个约 13 分钟）；
  * 默认从 1 扫到 3000，命中即停；--workers>1 用线程池并发（H5 无锁定，实测 5 连错不封）；
  * 命中后先跑一次 session 自检（Run/getRecord），再把档案写进 schools.json。
"""
from __future__ import annotations

import argparse
import json
import sys
import threading
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from login import H5  # noqa: E402
from schools import registry  # noqa: E402

LOCK = threading.Lock()


def parse_ids(spec: str) -> list[int]:
    out: list[int] = []
    for part in spec.split(","):
        part = part.strip()
        if not part:
            continue
        if "-" in part:
            a, b = part.split("-", 1)
            out.extend(range(int(a), int(b) + 1))
        else:
            out.append(int(part))
    return out


def try_login(student: str, password: str, school_id: int, retries: int = 2):
    """返回 (school_id, 响应 dict)。status==1 即命中。"""
    h5 = H5(school_id=school_id)
    for _ in range(retries):
        try:
            r = h5.login(student, password, ocr_retries=2, verbose=False)
        except Exception as e:
            return school_id, {"status": -1, "info": f"{type(e).__name__}: {e}"}
        if not isinstance(r, dict):
            continue
        if r.get("status") == 1:
            return school_id, r
        # 「验证码错误」→ 换码重试；其他（学号或密码错误）直接否定该 school_id
        if r.get("info") == "验证码错误":
            continue
        return school_id, r
    return school_id, {"status": 0, "info": "验证码多次失败"}


def main(argv=None):
    ap = argparse.ArgumentParser(description="扫描并认领学校 school_id")
    ap.add_argument("--student", required=True)
    ap.add_argument("--password", required=True)
    ap.add_argument("--ids", default="1-3000", help="候选 id，如 1-2000 或 1,7,837")
    ap.add_argument("--workers", type=int, default=1)
    ap.add_argument("--name", default="", help="命中后写进档案的中文名")
    ap.add_argument("--slug", default="", help="命中后写进档案的短名")
    ap.add_argument("--json", default="", help="把每次结果写到该文件，便于复查")
    a = ap.parse_args(argv)

    ids = parse_ids(a.ids)
    print(f"候选 {len(ids)} 个 school_id，workers={a.workers}")
    hits: list[tuple[int, dict]] = []
    log = open(a.json, "w", encoding="utf-8") if a.json else None

    def work(sid: int):
        sid, r = try_login(a.student, a.password, sid)
        info = r.get("info") if isinstance(r, dict) else str(r)[:60]
        st = r.get("status") if isinstance(r, dict) else "?"
        with LOCK:
            if log:
                log.write(json.dumps({"school_id": sid, "status": st, "info": info},
                                     ensure_ascii=False) + "\n")
                log.flush()
            if st == 1:
                print(f"  [命中] school_id={sid}")
            elif st not in (0, 101):
                print(f"  [异常] id={sid} status={st} {info}")
        return sid, r

    try:
        if a.workers > 1:
            with ThreadPoolExecutor(max_workers=a.workers) as ex:
                futs = [ex.submit(work, sid) for sid in ids]
                for f in as_completed(futs):
                    sid, r = f.result()
                    if isinstance(r, dict) and r.get("status") == 1:
                        hits.append((sid, r))
                        for g in futs:
                            g.cancel()
                        break
        else:
            for sid in ids:
                sid, r = work(sid)
                if isinstance(r, dict) and r.get("status") == 1:
                    hits.append((sid, r))
                    break
    finally:
        if log:
            log.close()

    if not hits:
        print("没有命中：账号密码或候选范围需要调整（也可能是异平台，见 docs/12）")
        return 1

    sid, r = hits[0]
    print("\n命中详情：", json.dumps(r, ensure_ascii=False)[:400])
    prof = registry.add(sid, slug=a.slug or f"school-{sid}", name=a.name or f"未收录({sid})",
                        verified=False)
    print(f"档案已写入 schools.json：{prof.slug} / id={sid} / {prof.name}")

    # 命中后立刻自检（H5 侧只读接口）
    h5 = H5(school_id=sid)
    h5.login(a.student, a.password, ocr_retries=2, verbose=False)
    try:
        chk = h5.session_check()
        print("session 自检：", json.dumps(chk, ensure_ascii=False)[:400])
    except Exception as e:
        print("自检失败：", type(e).__name__, e)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())