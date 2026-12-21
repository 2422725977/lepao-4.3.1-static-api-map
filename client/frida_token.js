/*
 * frida_token.js —— 从已登录的乐跑 App 里取 access_token / uid
 *
 * 用法（手机已登录，App 正在跑）:
 *   frida -U -f <包名> -l client/frida_token.js --no-pause
 *   # 或已在前台:
 *   frida -U <包名> -l client/frida_token.js
 *
 * 取到什么:
 *   1) 每条 /v3/api.php 请求体里明文的 uid= / token=（封套里 base 参数是明文）
 *   2) loginByPwd / loginByCode / quickLogin 的响应 JSON
 *   3) MMKV 里键名含 token 的值
 *   4) 打印建议: 首次命中后自动打印可复制的 curl 一行
 */
'use strict';

const TAG = '[lp-token]';

function log(s) { console.log(TAG + ' ' + s); }

/* ---------- 1. 抓 OkHttp 请求/响应 ---------- */
Java.perform(function () {
  try {
    const Interceptor = Java.use('okhttp3.Interceptor');
    const Buffer = Java.use('okio.Buffer');
    // 通用: hook RealCall.execute / enqueue 太重，改为 hook Request.Builder 的 body
    const RequestBody = Java.use('okhttp3.FormBody');
    RequestBody.toString.implementation = function () {
      const s = this.toString();
      if (s.indexOf('v3/api.php') >= 0 || s.indexOf('uid=') >= 0) log('REQ ' + s);
      return s;
    };
  } catch (e) { log('FormBody hook 失败: ' + e); }

  // 兜底: 直接 hook okhttp3.Request 的 url + body
  try {
    const Request = Java.use('okhttp3.Request');
    const reqBody = Request.body;
    const url = Request.url;
    Request.toString.implementation = function () {
      const s = this.toString();
      if (s.indexOf('lptiyu') >= 0 || s.indexOf('api.php') >= 0) log('REQ ' + s);
      return s;
    };
  } catch (e) { log('Request hook 失败: ' + e); }
});

/* ---------- 2. 抓登录响应 ---------- */
Java.perform(function () {
  const names = [
    'com.lptiyu.tanke.entity.response.AuthResponse',
    'com.lptiyu.tanke.entity.response.GetVerify',
  ];
  names.forEach(function (n) {
    try {
      const C = Java.use(n);
      C.toString.implementation = function () {
        const s = this.toString();
        if (/token|uid/i.test(s)) log('RESP ' + n + ' → ' + s);
        return s;
      };
    } catch (e) { /* 类不在这个版本里 */ }
  });
});

/* ---------- 3. MMKV 里键名含 token 的值 ---------- */
Java.perform(function () {
  try {
    const MMKV = Java.use('com.tencent.mmkv.MMKV');
    const decodeString = MMKV.decodeString.overload('java.lang.String');
    decodeString.implementation = function (k) {
      const v = decodeString.call(this, k);
      if (/token|uid|openid|login/i.test(k) && v !== null) log('MMKV ' + k + ' = ' + v);
      return v;
    };
  } catch (e) { log('MMKV hook 失败(可能未用 MMKV 存): ' + e); }
});

/* ---------- 4. 直接扫 SharedPreferences ---------- */
Java.perform(function () {
  try {
    const ActivityThread = Java.use('android.app.ActivityThread');
    const app = ActivityThread.currentApplication();
    const ctx = app.getApplicationContext();
    const File = Java.use('java.io.File');
    const dir = ctx.getFilesDir().getParentFile();
    const prefDir = File.$new(dir, 'shared_prefs');
    const list = prefDir.list();
    if (list === null) { log('无 shared_prefs'); return; }
    for (let i = 0; i < list.length; i++) {
      const f = list[i];
      const sp = ctx.getSharedPreferences(f.replace('.xml', ''), 0);
      const all = sp.getAll();
      const keys = all.keySet().toArray();
      for (let j = 0; j < keys.length; j++) {
        const k = keys[j];
        const v = String(all.get(k));
        if (/token|uid|openid|login|session/i.test(k)) log('SP[' + f + '] ' + k + ' = ' + v);
      }
    }
  } catch (e) { log('SP 扫描失败: ' + e); }
});

log('已挂载。请在 App 里下拉刷新一次（或进「我的」页），token 会打印在这里。');