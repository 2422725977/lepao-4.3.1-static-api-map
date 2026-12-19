#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""login.py —— 免微信登录（H5 学号+密码+验证码）与 v3 口令登录探测

两条通道（2026-12-19 在本机实测）:
  A. H5 独立应用  https://api3.lptiyu.com/bdlp_h5_fitness_test/public/index.php
     GET  index/Login/getToken                → {"status":1,"code":"<v-token>"}
     GET  index/Login/verify?token=&random=   → PNG + Set-Cookie PHPSESSID（每请求轮换）
     POST index/Login/login {school_id,student_num,password,verify,login_type:2,token}
     成功只有 PHPSESSID session（响应无 token 字段）
  B. v3 主 API    https://api3.lptiyu.com/v3/api.php
     WpLogin/loginByPwd  → 已确认为**已实现**的方法（空参返回「参数错误」而非「非法请求」），
     卡在参数名未定；--probe 会打印所有尝试，拿到正确组合即可直出 access_token。

用法:
  python3 client/login.py --probe                        # 只探测，不提交账号
  python3 client/login.py --student 20230001 --password 'x' --captcha-out cap.png
  python3 client/login.py --student ... --password ... --verify 1234   # 手工填码（推荐）
  LEPAO_STUDENT / LEPAO_PASSWORD 环境变量亦可
"""
from __future__ import annotations

import argparse
import json
import os
import ssl
import sys
import time
import urllib.parse
import http.client
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import protocol as P

H5_HOST = "api3.lptiyu.com"
H5_BASE = "/bdlp_h5_fitness_test/public/index.php"
V3_HOST = "api3.lptiyu.com"
V3_PATH = "/v3/api.php/"
SCHOOL_ID = int(os.environ.get("LEPAO_SCHOOL_ID", "837"))
REFERER = P.REFERER
UA_WX = P.UA
_CTX = ssl.create_default_context()
_CTX.check_hostname = False
_CTX.verify_mode = ssl.CERT_NONE


def _req(host: str, method: str, path: str, body: bytes | None = None,
         cookie: str = "", headers: dict | None = None, timeout: int = 15):
    conn = http.client.HTTPSConnection(host, timeout=timeout, context=_CTX)
    h = {"Host": host, "User-Agent": UA_WX, "Referer": REFERER,
         "Accept-Encoding": "gzip, deflate"}
    if body is not None:
        h["Content-Type"] = "application/x-www-form-urlencoded"
    if cookie:
        h["Cookie"] = cookie
    if headers:
        h.update(headers)
    conn.request(method, path, body=body, headers=h)
    r = conn.getresponse()
    data = r.read()
    new_cookie = (r.getheader("Set-Cookie") or "").split(";")[0]
    enc = r.getheader("Content-Encoding")
    conn.close()
    return r.status, P.decode_body(data, enc), new_cookie


class H5:
    def __init__(self, host: str = H5_HOST, base: str = H5_BASE,
                 school_id: int = SCHOOL_ID):
        self.host, self.base, self.school_id = host, base, school_id
        self.cookie = ""
        self.v_token = ""

    def get(self, path: str, raw=False):
        st, data, cookie = _req(self.host, "GET", self.base + path, cookie=self.cookie)
        if cookie:
            self.cookie = cookie
        if raw:
            return st, data
        try:
            return st, json.loads(data.decode("utf-8", "replace"))
        except Exception:
            return st, data[:200]

    def post(self, module: str, method: str, params: dict, raw=False):
        body = urllib.parse.urlencode(params).encode()
        st, data, cookie = _req(self.host, "POST", f"{self.base}/index/{module}/{method}",
                                body=body, cookie=self.cookie)
        if cookie:
            self.cookie = cookie
        if raw:
            return st, data
        try:
            return st, json.loads(data.decode("utf-8", "replace"))
        except Exception:
            return st, data[:200]

    # ---------------------------------------------------------------- 验证码
    def new_captcha(self, out: Path | None = None):
        """取 v-token + 验证码 PNG；返回 (v_token, png_bytes)。"""
        st, j = self.get("/index/Login/getToken")
        if not isinstance(j, dict) or j.get("status") != 1:
            raise RuntimeError(f"getToken 失败: {st} {j}")
        self.v_token = j["code"]
        st, png = self.get(f"/index/Login/verify?token={self.v_token}"
                           f"&random={int(time.time() * 1000)}", raw=True)
        if out:
            Path(out).write_bytes(png)
        return self.v_token, png

    def ocr(self, png: bytes) -> str:
        try:
            import ddddocr
        except ImportError:
            return ""
        return ddddocr.DdddOcr(show_ad=False).classification(png)

    def login(self, student_num: str, password: str, verify: str = "",
              captcha_out=None, ocr_retries: int = 3, verbose=True):
        """学号+密码+验证码。verify 为空时用 OCR；都失败返回 None。"""
        for attempt in range(ocr_retries if not verify else 1):
            vt, png = self.new_captcha(captcha_out)
            code = verify if verify else self.ocr(png)
            if verify and attempt == 0:
                pass
            if not code:
                if verbose:
                    print(f"[h5] 第{attempt + 1}次：需要人工看图 {captcha_out}")
                return {"need_verify": True, "v_token": vt, "captcha_path": str(captcha_out)}
            st, j = self.post("Login", "login", {
                "school_id": self.school_id, "student_num": student_num,
                "password": password, "verify": code, "login_type": 2, "token": vt,
            })
            info = j.get("info") if isinstance(j, dict) else str(j)[:80]
            if verbose:
                print(f"[h5] 第{attempt + 1}次 OCR={code!r} → status={j.get('status') if isinstance(j, dict) else '?'} {info}")
            if isinstance(j, dict) and j.get("status") == 1:
                return j
            if isinstance(j, dict) and info == "验证码错误" and not verify:
                continue
            return j
        return None

    def session_check(self, year="2025"):
        out = {}
        for mod, meth, params in (("Index", "checkLogin", {}),
                                  ("Report", "getStudentScore", {"year_num": year}),
                                  ("Offline", "index", {})):
            st, j = self.post(mod, meth, params)
            out[f"{mod}/{meth}"] = j if isinstance(j, dict) else str(j)[:80]
        return out


def probe(verbose=True):
    """不提交账号，只确认通道是否活着、v3 口令登录参数缺什么。"""
    rep = {}
    h5 = H5()
    try:
        st, j = h5.get("/index/Login/getToken")
        rep["h5_getToken"] = {"http": st, "status": j.get("status") if isinstance(j, dict) else None}
        if isinstance(j, dict) and j.get("status") == 1:
            vt = j["code"]
            st, png = h5.get(f"/index/Login/verify?token={vt}&random={int(time.time()*1000)}", raw=True)
            rep["h5_verify"] = {"http": st, "png_bytes": len(png),
                                "magic_ok": png[:8] == b"\x89PNG\r\n\x1a\n"}
    except Exception as e:
        rep["h5_getToken"] = f"ERR {type(e).__name__}: {e}"

    v3 = P.V3Client(uid="0", token="", school_id=SCHOOL_ID,
                    student_num="TEST", host=V3_HOST)
    rep["v3"] = {}
    for p in ("WpLogin/loginByPwd", "WpLogin/loginByCode", "Run/getTimestampV278"):
        try:
            r = v3.post(V3_PATH + p, flag=True)
            rep["v3"][p] = {"status": r.get("status"), "info": str(r.get("info"))[:50]}
        except Exception as e:
            rep["v3"][p] = f"ERR {type(e).__name__}"
    if verbose:
        print(json.dumps(rep, ensure_ascii=False, indent=2))
    return rep


def main(argv=None):
    ap = argparse.ArgumentParser(description="乐跑 H5 登录 / v3 口令登录探测")
    ap.add_argument("--probe", action="store_true", help="只探测通道，不提交账号")
    ap.add_argument("--student", default=os.environ.get("LEPAO_STUDENT", ""))
    ap.add_argument("--password", default=os.environ.get("LEPAO_PASSWORD", ""))
    ap.add_argument("--verify", default="", help="手工填写验证码（不填则 OCR）")
    ap.add_argument("--captcha-out", default="captcha.png")
    ap.add_argument("--check", action="store_true", help="登录后跑 session 自检")
    a = ap.parse_args(argv)

    if a.probe:
        probe()
        return 0

    if not (a.student and a.password):
        ap.error("需要 --student 与 --password（或 LEPAO_STUDENT / LEPAO_PASSWORD）")

    h5 = H5()
    r = h5.login(a.student, a.password, verify=a.verify, captcha_out=a.captcha_out)
    if isinstance(r, dict) and r.get("need_verify"):
        print(f"验证码已存 {r['captcha_path']}，填好后重跑并加 --verify <码>")
        return 2
    if not (isinstance(r, dict) and r.get("status") == 1):
        print("登录未成功：", json.dumps(r, ensure_ascii=False)[:300])
        return 1

    print("H5 登录成功，PHPSESSID =", h5.cookie[:24] + "…")
    out = {"h5": r, "cookie": h5.cookie}
    if a.check:
        out["session_check"] = h5.session_check()
        print(json.dumps(out["session_check"], ensure_ascii=False, indent=2))
    print(json.dumps(out, ensure_ascii=False)[:600])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())