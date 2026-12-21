# 18 手机号验证码登录：这次探到哪一步了（2026-12-22 00:17）

## 结论一句话

**`Login/getCodeV300` 活着（明文 form 能打进去，回 {"status":0,"info":"参数错误"}），
但它的参数键名没被现有 dex 明文池覆盖；本轮换了 20+ 组候选，服务端一律回「参数错误」，
没触发任何短信。** 不是号码问题，也不是封 IP（同秒 GET 只回「非法请求」，加密体回 101）。

## 这一轮实测到的「新事实」

1. **V3Client.post 对这个方法会 400（nginx 纯 HTML）**，但**同样加密体用 urllib 发会 200**。
   原因没定死（怀疑是 http.client 发头顺序/大小写触发网关），**结论：打这个方法别用 V3Client，直接 urllib**。
2. 明文 form（`data={"phone":...}`）→ 200 `{"status":0,"info":"参数错误"}`
   ；空 `data=` → 同；GET / 空 POST → `{"status":0,"info":"非法请求"}`（方法存在）。
3. 用「完整 v3 封套」（AES 加密后的 data + timestamp/version/nonce/ostype/sign + base 键）→ **101 登录信息失效**
   ⇒ 该方法**要么要求已登录，要么要求 `app_key` 等额外鉴权字段**；而裸 JSON 时它先做入参校验、还没到鉴权。
   **能拿到「参数错误」以外的话，就说明入参过了。本轮没拿到过。**
4. 已试、全部回「参数错误」的候选键（值都用真号 15736131929）：
   - `phone` / `mobile` / `tel` / `user_phone` / `phonenumber` / `cell` / `phone_num`
   - 附加 `type`：`"0"/"1"/"2"`、int `0/1`、`code_type`、`scene`、`sms_type`
   - 附加 `img_code` / `imgCode` / `check_code` / `captcha` / `verify_code` / `geetest_challenge`
   - data 形态：明文 JSON、base64 过的 JSON、JSON 数组、urlencoded 串、整数/纯字符串、空/ null
   - `ostype`：5 / 1 / 2 / 空；加 `school_id` / `app_key` / `verify`
   - 去掉 base 里 `school_id`/`uid`/`token` 任一或全部（加密体，仍 101）
5. 明文打 `WpLogin/loginByPwd`、`WpLogin/loginByCode`（带 APP_ID 与 ty/code）→ 都是「参数错误」（和上一轮一致）。
6. 加密体打 `UserAccount/getQRCodeInfo` / `Login/getQRCode` / `Login/qrLogin` → 101（都要求登录）。

## 下一步（卡点就在这）

- 真正的键名只可能在 **VMP 段**（dex 明文池里没有 `getCodeV300` 的调用参数）；
- 要从「参数错误」跳到下一步，只有两条路：
  **（a）你手机上的 App 能跑起来**（未 root 机，或藏好 root），我抓一次真实发码请求 → 立刻照抄；
  **（b）你提供一次真实抓包**（HTTP 那行就够：`data=` 解出来的 JSON 里有哪些键）。

## 顺手记录：这台 rooted 机为什么一直 `No2`

`UniverseSecNo2: [hit] No2` 是加固层检测命中（root 环境），随后 `signal 9` 自杀；
`ro.debuggable`、清数据、卸残留模块都无效（见 docs/17）。要跑起来：
Magisk 里隐藏应用 + Zygisk DenyList 勾 `com.lptiyu.tanke` + Shamiko（注意本机有「自动神仙救砖」会重置设置）。
