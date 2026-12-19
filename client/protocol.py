#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""client/protocol.py — 步道乐跑 v3 小程序协议实现（可直接发请求）

算法与指纹实证来源：本地私有仓库 `ctbu-lepao`（`lepaorun/lepao/{crypto,transport,v3api}.py`），
其自身标注为「小程序 wxapkg 反编译 + 安卓真机抓包逐字节验证」。本文件是该实现的最小可移植版。

组成：
  * encrypt_data / decrypt_data  AES-128-CBC + PKCS7 → base64
  * sign_md5                     键升序拼接 k+v + secret → md5 hex
  * random6                      6 位 nonce
  * post_form                    真机指纹头（全小写、固定顺序、loginByCode/stopRunV278 带 flag）
  * V3Client                     POST /v3/api.php/{Module}/{method}

密钥从环境变量读，未设置时用仓库内占位符：
  LEPAO_AES_KEY / LEPAO_AES_IV / LEPAO_SIGN_KEY / LEPAO_PROXY
"""
from __future__ import annotations

import base64
import gzip
import hashlib
import http.client
import json
import os
import random
import time
import urllib.parse
import zlib

try:
    from Crypto.Cipher import AES
    from Crypto.Util.Padding import pad, unpad
except ImportError:  # pragma: no cover
    AES = None

try:
    import brotli as _brotli
except ImportError:
    try:
        import brotlicffi as _brotli
    except ImportError:
        _brotli = None

# ── 常量（占位符，运行时由环境变量覆盖）──
AES_KEY = os.environ.get("LEPAO_AES_KEY", "Wet2C8d34f62ndi3").encode()
AES_IV = os.environ.get("LEPAO_AES_IV", "K6iv85jBD8jgf32D").encode()
SIGN_KEY = os.environ.get("LEPAO_SIGN_KEY", "rDJiNB9j7vD2")

APP_ID = "wxf94c4ddb63d87ede"
REFERER = f"https://servicewechat.com/{APP_ID}/32/page-frame.html"
UA = ("Mozilla/5.0 (iPhone; CPU iPhone OS 11_3 like Mac OS X) "
      "AppleWebKit/605.1.15 (KHTML, like Gecko) Mobile/15E217 MicroMessenger/6.8.0(0x16080000) "
      "NetType/WIFI Language/en Branch/Br_trunk MiniProgramEnv/M")
OSTYPE_WX = 5
# 真机实测：会话接口与登录出口同态，常态走代理（mitm→Clash），直连会 101
PROXY = os.environ.get("LEPAO_PROXY") or None


class V3Error(Exception):
    def __init__(self, code, msg=""):
        self.code, self.msg = code, msg
        super().__init__(f"V3Error({code}) {msg[:200]}")


# ───────────────────────────── 加密 / 签名 ─────────────────────────────
def encrypt_data(plaintext: str) -> str:
    if AES is None:
        raise RuntimeError("需要 pycryptodome: pip install pycryptodome")
    c = AES.new(AES_KEY, AES.MODE_CBC, AES_IV)
    return base64.b64encode(c.encrypt(pad(plaintext.encode(), 16))).decode()


def decrypt_data(b64: str) -> str:
    c = AES.new(AES_KEY, AES.MODE_CBC, AES_IV)
    return unpad(c.decrypt(base64.b64decode(b64)), 16).decode()


def sign_md5(params: dict, secret: str = SIGN_KEY) -> str:
    concat = "".join(f"{k}{params[k]}" for k in sorted(params))
    return hashlib.md5((concat + secret).encode()).hexdigest()


def random6() -> str:
    return str(int(1e6 * random.random()) + 1e6)[1:7]


# ───────────────────────────── 传输层 ─────────────────────────────
def make_conn(host: str, port: int = 443, timeout: int = 15, proxy: str | None = None):
    if proxy and ":" in proxy:
        ph, pp = proxy.rsplit(":", 1)
        conn = http.client.HTTPSConnection(ph, int(pp), timeout=timeout)
        conn.set_tunnel(host, port)
    else:
        conn = http.client.HTTPSConnection(host, port, timeout=timeout)
    try:
        conn.default_headers.clear()
    except Exception:
        pass
    return conn


def post_form(conn, path: str, body: bytes, flag: bool = False, referer: str = ""):
    """真机指纹：头名全小写 + 固定顺序；flag 头仅 loginByCode/stopRunV278 有。"""
    conn.putrequest("POST", path, skip_accept_encoding=True)
    conn.putheader("content-length", str(len(body)))
    conn.putheader("content-type", "application/x-www-form-urlencoded")
    if flag:
        conn.putheader("flag", "[object Boolean]")
    conn.putheader("charset", "utf-8")
    conn.putheader("referer", referer or REFERER)
    conn.putheader("user-agent", UA)
    conn.putheader("accept-encoding", "gzip, deflate, br" if _brotli else "gzip, deflate")
    conn.endheaders(body)
    return conn.getresponse()


def decode_body(raw: bytes, enc: str | None) -> bytes:
    e = (enc or "").lower()
    try:
        if "gzip" in e:
            return gzip.decompress(raw)
        if "br" in e and _brotli:
            return _brotli.decompress(raw)
        if "deflate" in e:
            try:
                return zlib.decompress(raw, -15)
            except zlib.error:
                return zlib.decompress(raw)
    except Exception:
        return raw
    return raw


# ───────────────────────────── 客户端 ─────────────────────────────
class V3Client:
    def __init__(self, uid, token, school_id, student_num="", card_id="",
                 term_id=0, course_id=0, class_id=0, host="api3.lptiyu.com",
                 timeout=15, proxy: str | None = None, pace: float = 0.0,
                 referer: str = ""):
        self.host, self.timeout = host, timeout
        self.referer = referer
        self.proxy = proxy if proxy is not None else PROXY
        self.pace = pace
        self._last = 0.0
        self.base = {
            "uid": str(uid), "token": token, "school_id": str(school_id),
            "term_id": term_id, "course_id": course_id, "class_id": class_id,
            "student_num": student_num, "card_id": card_id or student_num,
        }
        self.wire: list[dict] = []

    def _pace(self):
        if self.pace > 0:
            d = time.time() - self._last
            if d < self.pace:
                time.sleep(self.pace - d)
        self._last = time.time()

    def post(self, path: str, biz: dict | None = None, flag: bool = False) -> dict:
        self._pace()
        p = dict(self.base)
        p.update({"timestamp": int(time.time()), "version": 1,
                  "nonce": random6(), "ostype": OSTYPE_WX})
        if biz:
            p.update(biz)
        p["sign"] = sign_md5(p)
        body = urllib.parse.urlencode(
            {"ostype": OSTYPE_WX, "data": encrypt_data(json.dumps(p, ensure_ascii=False))}
        ).encode()

        conn = make_conn(self.host, 443, self.timeout, self.proxy)
        resp = post_form(conn, path, body, flag=flag, referer=self.referer)
        raw = resp.read()
        conn.close()
        text = decode_body(raw, resp.getheader("Content-Encoding")).decode("utf-8", "replace")
        try:
            j = json.loads(text)
        except Exception:
            raise V3Error(resp.status, f"非 JSON 响应: {text[:200]}")
        if isinstance(j.get("data"), str) and len(j["data"]) > 32:
            try:
                j = json.loads(decrypt_data(j["data"]))
            except Exception:
                pass
        self.wire.append({"dir": "resp", "path": path, "status": resp.status,
                          "plain_req": p, "resp": j})
        return j

    # ── 端点（均为真机实测存在）
    def get_school_info(self):
        return self.post("/v3/api.php/WpLogin/getSchoolInfo", {})

    def before_run(self):
        return self.post("/v3/api.php/Run2/beforeRunV260", {})

    def set_run_zone(self, zone_id):
        return self.post("/v3/api.php/Run/setRunZone", {"run_zone_id": str(zone_id)})

    def get_term_list(self):
        return self.post("/v3/api.php/WpRun/getTermList", {})

    def get_term_run_record(self, term_id, page=1):
        return self.post("/v3/api.php/WpRun/getTermRunRecord",
                         {"term_id": str(term_id), "page": page})

    def get_timestamp(self):
        r = self.post("/v3/api.php/Run/getTimestampV278", {})
        try:
            return int(r["timestamp"])
        except Exception:
            return int(time.time())

    def get_oss_sts(self):
        return self.post("/v3/api.php/WpIndex/getOssSts", {})

    def stop_run(self, biz: dict):
        return self.post("/v3/api.php/Run/stopRunV278", biz, flag=True)

    def record_detail(self, record_id, year=None):
        import datetime
        return self.post("/v3/api.php/Run/recordDetailV270",
                         {"record_id": str(record_id),
                          "year_num": year or str(datetime.date.today().year)})

    def login_by_code(self, code, ty="2"):
        return self.post("/v3/api.php/WpLogin/loginByCode",
                         {"app_key": APP_ID, "nickname": "", "avatar": "",
                          "ty": ty, "code": code}, flag=True)