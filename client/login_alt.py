#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""login_alt.py —— 学号密码之外的 6 条登录路（扫码 / refresh / 短信码）

设计原则：
  * 一条请求一条路，默认 12s 节流（api3 网关 <5 条/分钟就 400 封口，实测）；
  * 键名未知的接口走候选表，命中条件写死（出现 token/status==1），避免瞎猜当成成功；
  * 不打印密码，不回显 refresh_token 全文；
  * 成功后 token 落 ~/.lepao/token.json（0600），供 lepao_client.py 直接读。

用法:
  python3 client/login_alt.py --probe                  # 只探存在性，不发多余请求
  python3 client/login_alt.py --qr --out /tmp/qr.png   # ② 扫码登录（最推荐）
  python3 client/login_alt.py --qr --poll              # 起票并轮询到 LOGIN_DONE
  python3 client/login_alt.py --refresh '<refresh>'    # ③ refresh_token 续期
  python3 client/login_alt.py --sms-send  --phone 138... --school 837
  python3 client/login_alt.py --sms-login --phone 138... --code 123456 --school 837
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from protocol import V3Client, V3Error  # noqa: E402

TOKEN_STORE = Path.home() / ".lepao" / "token.json"

# ---- 候选表（键名/方法名均来自 dex 明文池与实测，未验证的成对给出） ----
PROBE = [
    "Login/RefreshToken", "Login/getCodeV300", "Login/quickLoginV339",
    "Login/quickAuthStudent", "Login/checkAppRedirect", "Login/UserPrivacy",
    "UserAccount/getQRCodeInfo", "UserAccount/checkPwd", "UserAccount/resetPwd",
    "WpLogin/loginByPwd", "WpLogin/loginByCode",
]
QR_START = ["UserAccount/getQRCodeInfo", "Login/getQRCode", "UserAccount/getQrCode",
            "Login/qrLogin", "UserAccount/qrLoginStart", "Login/getQRLoginCode"]
QR_STATUS = ["Login/qrLoginStatus", "UserAccount/getQrLoginStatus", "Login/checkQrLogin",
             "UserAccount/checkQRCodeStatus", "Login/getQRCodeStatus", "UserAccount/qrLoginStatus"]
QR_TICKET_KEYS = ["qr_id", "qrId", "uuid", "ticket", "key", "code", "scene"]
REFRESH_KEYS = ["refresh_token", "refreshToken", "refreshtoken", "token", "rtoken"]
SMS_SEND_KEYS = {"phone": ["phone", "mobile", "tel"], "type": ["type", "code_type", "scene", "sms_type"]}
SMS_LOGIN_KEYS = {"phone": ["phone", "mobile", "tel"], "code": ["code", "sms_code", "verify", "vcode"],
                  "school": ["school_id", "schoolId"]}
DONE_WORDS = ("LOGIN_DONE", "已确认", "登录成功")


class Pacer:
    def __init__(self, gap: float):
        self.gap = gap
        self.last = 0.0

    def wait(self):
        if self.gap <= 0:
            return
        dt = time.time() - self.last
        if dt < self.gap:
            time.sleep(self.gap - dt)
        self.last = time.time()


def _is_hit(r: dict) -> bool:
    if not isinstance(r, dict):
        return False
    if r.get("status") == 1 and ("token" in json.dumps(r, ensure_ascii=False).lower()
                                 or r.get("data")):
        return True
    for k in ("access_token", "token", "accessToken", "refresh_token"):
        v = r.get(k)
        if isinstance(v, str) and len(v) > 8:
            return True
        if isinstance(r.get("data"), dict):
            v = r["data"].get(k)
            if isinstance(v, str) and len(v) > 8:
                return True
    return False


def _grab(r: dict) -> dict:
    """从响应里捞出 uid/token/refresh。"""
    d = r.get("data") if isinstance(r.get("data"), dict) else r
    out = {}
    for k in ("uid", "user_id", "userId", "student_num"):
        if isinstance(d.get(k), (str, int)):
            out["uid"] = str(d[k])
            break
    for k in ("access_token", "token", "accessToken"):
        if isinstance(d.get(k), str) and len(d[k]) > 8:
            out["token"] = d[k]
            break
    for k in ("refresh_token", "refreshToken"):
        if isinstance(d.get(k), str) and len(d[k]) > 8:
            out["refresh"] = d[k]
            break
    return out


def save_token(info: dict):
    if not info.get("token"):
        return
    TOKEN_STORE.parent.mkdir(parents=True, exist_ok=True)
    TOKEN_STORE.write_text(json.dumps(info, ensure_ascii=False, indent=2), encoding="utf-8")
    os.chmod(TOKEN_STORE, 0o600)
    print(f"token 已保存 → {TOKEN_STORE}（uid={info.get('uid')}，token 长度 {len(info['token'])}）")


def post_safe(cli: V3Client, method: str, biz: dict, pacer: Pacer):
    pacer.wait()
    try:
        r = cli.post(method, biz)
        ok = isinstance(r, dict)
        print(f"  {method:34s} {'OK' if ok else 'HTML'} {json.dumps(r, ensure_ascii=False)[:160] if ok else ''}")
        return r if ok else None
    except V3Error as e:
        print(f"  {method:34s} V3Error({e.code}) {str(e)[:70].replace(chr(10), ' ')}")
        return None
    except Exception as e:
        print(f"  {method:34s} ERR {type(e).__name__} {str(e)[:70]}")
        return None


def try_keys(cli, method, keymap, values, school_id, pacer, extra=None):
    """对同一方法尝试多组键名组合。"""
    import itertools
    names = list(keymap)
    pools = [keymap[n] for n in names]
    for combo in itertools.product(*pools):
        biz = {k: values[n] for k, n in zip(combo, names)}
        if extra:
            biz.update(extra)
        r = post_safe(cli, method, biz, pacer)
        if r is not None:
            return r
    return None


def do_probe(cli, pacer):
    print("=== 探存在性（节流中，别急） ===")
    for m in PROBE:
        post_safe(cli, m, {}, pacer)


def do_qr(cli, pacer, out: str | None, poll: bool):
    print("=== 扫码登录：起票 ===")
    resp = None
    for m in QR_START:
        r = post_safe(cli, m, {}, pacer)
        if r is not None and r.get("status") != 101:
            resp, method = r, m
            break
    if resp is None:
        print("起票接口未探到（可能需要先 Login/UserPrivacy 同意协议，或方法名在 VMP 段）")
        return 1
    payload = json.dumps(resp, ensure_ascii=False)
    print(f"\n起票响应（{method}）：{payload[:400]}")
    ticket = None
    d = resp.get("data") if isinstance(resp.get("data"), dict) else resp
    for k in QR_TICKET_KEYS:
        if isinstance(d.get(k), (str, int)):
            ticket = str(d[k])
            print(f"ticket[{k}] = {ticket}")
            break
    text = d.get("qr_url") or d.get("url") or d.get("qrcode") or d.get("qr_content") or ticket
    if text:
        _render_qr(str(text), out)
    if not poll:
        print("\n把上面的二维码用【已登录乐跑的手机 App】扫一下，然后加 --poll 重新跑，或直接告诉我扫完了。")
        return 0
    print("\n=== 轮询扫码状态（每 3s，最多 90s） ===")
    for i in range(30):
        time.sleep(3)
        for m in QR_STATUS:
            r = post_safe(cli, m, {k: ticket for k in QR_TICKET_KEYS[:1]} if ticket else {}, Pacer(0))
            if r is None:
                continue
            s = json.dumps(r, ensure_ascii=False)
            print(f"  [{i}] {m} → {s[:140]}")
            if any(w in s for w in DONE_WORDS):
                info = _grab(r)
                if info.get("token"):
                    save_token(info)
                    return 0
    print("90s 内未见 LOGIN_DONE")
    return 1


def _render_qr(text: str, out: str | None):
    try:
        import qrcode  # type: ignore
    except Exception:
        print(f"(未装 qrcode，二维码内容原样给出) {text}")
    else:
        qr = qrcode.QRCode(border=2)
        qr.add_data(text)
        qr.make()
        qr.print_ascii(invert=True)
        if out:
            qr.make_image().save(out)
            print(f"二维码 PNG → {out}")
    print(f"二维码内容：{text}")


def do_refresh(cli, pacer, val: str):
    print("=== refresh_token 换 access_token ===")
    masked = val[:4] + "…" + val[-4:] if len(val) > 10 else "***"
    print(f"输入 refresh（{masked}，长度 {len(val)}）")
    for k in REFRESH_KEYS:
        r = post_safe(cli, "Login/RefreshToken", {k: val}, pacer)
        if _is_hit(r or {}):
            save_token(_grab(r))
            return 0
    print("键名都未命中（可能字段叫 refresh 或需要 uid 一起给）")
    return 1


def do_sms(cli, pacer, phone: str, code: str | None, school: str):
    if code is None:
        print("=== 发短信码 ===")
        r = try_keys(cli, "Login/getCodeV300", SMS_SEND_KEYS,
                     {"phone": phone, "type": "1"}, school, pacer)
        print("结果:", json.dumps(r, ensure_ascii=False)[:300] if r else "无")
        return 0 if r else 1
    print("=== 短信码登录 ===")
    vals = {"phone": phone, "code": code, "school": school}
    r = try_keys(cli, "Login/quickLoginV339", SMS_LOGIN_KEYS, vals, school, pacer)
    if _is_hit(r or {}):
        save_token(_grab(r))
        return 0
    print("未拿到 token；返回原文见上（若提示验证码错误，说明键名对了，只是码过期）")
    return 1


def main() -> int:
    ap = argparse.ArgumentParser(description="学号密码之外的登录路")
    ap.add_argument("--host", default=os.environ.get("LEPAO_HOST", "api3.lptiyu.com"))
    ap.add_argument("--school", default=os.environ.get("LEPAO_SCHOOL_ID", "837"))
    ap.add_argument("--gap", type=float, default=12.0, help="请求间隔秒（默认 12，防 400 封口）")
    ap.add_argument("--fast", action="store_true", help="关闭节流（小心被封）")
    ap.add_argument("--probe", action="store_true")
    ap.add_argument("--qr", action="store_true")
    ap.add_argument("--poll", action="store_true")
    ap.add_argument("--out", default=None, help="二维码 PNG 输出路径")
    ap.add_argument("--refresh", default=None)
    ap.add_argument("--sms-send", dest="sms_send", action="store_true")
    ap.add_argument("--sms-login", dest="sms_login", action="store_true")
    ap.add_argument("--phone", default=None)
    ap.add_argument("--code", default=None)
    a = ap.parse_args()

    cli = V3Client(uid="", token="", school_id=a.school, host=a.host)
    pacer = Pacer(0 if a.fast else a.gap)

    if a.probe:
        do_probe(cli, pacer)
        return 0
    if a.qr:
        return do_qr(cli, pacer, a.out, a.poll)
    if a.refresh:
        return do_refresh(cli, pacer, a.refresh)
    if a.sms_send:
        return do_sms(cli, pacer, a.phone or "", None, a.school)
    if a.sms_login:
        return do_sms(cli, pacer, a.phone or "", a.code or "", a.school)
    ap.print_help()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())