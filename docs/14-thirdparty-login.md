# 14 为什么只看到「QQ / 微信」登录，以及怎么在这种情况下拿 token

## 一、结论：登录方式由服务端配置决定，学号是「绑定」不是「登录」

包内中文串（`zh_strings.json`，4,660 条）直接给出了这套逻辑：

| 串 | 含义 |
|---|---|
| `登录方式：` | 登录页按**当前配置**渲染方式列表，不是写死的 |
| `微信登录`、`QQ登录`、`手机号登录`、`扫码登录`、`扫码登录电脑后台` | 一共 5 种方式的文案都在包里 |
| `推荐登录后绑定QQ或微信,避免收不到验证码问题` | 第三方授权是**首选**，手机号是辅助 |
| `成功绑定学号`、`】由于每个学号只能绑定一个登录账号` | 学号是**绑定动作**，一个学号只挂一个账号 |
| `当前账户已绑定QQ，不能绑定微信` | 第三方账号与平台账号一一对应 |
| `学号:`、`学号不能为空`、`密码长度不足4位`、`两次输入密码不一致` | 密码登录的 UI/校验代码**仍在**，只是没渲染 |

再加上埋点名 `Android_Login_WX`、`Android_Login_QQ`、`Android_Login_Token`：
你看到的「只有 QQ / 微信」，是**这所学校/这个版本下发的登录方式配置只开了第三方授权**，
密码登录入口被后端开关关掉了（代码没删）。

⇒ 所以不要指望「找回密码框」；正确做法是**顺着第三方登录把 token 取出来**。

## 二、token 存在哪：MMKV，不在 `shared_prefs`

包里同时存在 `com.tencent.mmkv.MMKV` 与 `SharedPreferences`，且 `accessToken` /
`setAccessToken` / `accesstoken` 三个名字都在。MMKV 的落盘位置是：

```
/data/data/<包名>/files/mmkv/*          ← 主数据
/data/data/<包名>/shared_prefs/*.xml    ← 少量配置（token 也可能被镜像一份）
```

包名先用一条命令确认：

```bash
adb shell pm list packages | grep -i -E "lptiyu|lepao|tanke"
# 预期: package:com.lptiyu.tanke
```

## 三、三条取证路（按成本排）

### ① 有 root / 模拟器：直接拷（最快，1 分钟）

```bash
PKG=com.lptiyu.tanke
adb shell "su -c 'cp -r /data/data/$PKG/files/mmkv /sdcard/lp/'" 2>/dev/null \
  || adb shell "su -c 'cp -r /data/data/$PKG/shared_prefs /sdcard/lp/'"
adb pull /sdcard/lp ./lp_dump
strings ./lp_dump/* | grep -iE "token|uid|openid" | head -40
```

MMKV 默认不加密（除非 `MMKV.mmkvWithID(id, MMKV.MULTI_PROCESS)` + cryptKey），
拷出来的 `.crc`/无扩展名文件用 `strings` 就能读到 `accessToken` 那一条。

### ② 无 root：`run-as`（仅 debuggable 包有效）+ 备份

```bash
adb shell run-as $PKG ls files/mmkv          # 非 debuggable 会 Permission denied
adb backup -f lp.ab $PKG && dd if=lp.ab bs=1 skip=24 | zlib-flate -uncompress > lp.tar
```

### ③ 都拿不到：Frida / 抓包（`client/frida_token.js` 已写好）

```bash
frida -U -f $PKG -l client/frida_token.js --no-pause
# 然后在 App 里下拉刷新一次「我的」页
```

它会打印四类命中：`REQ`（请求体里明文 `uid=`/`token=`）、`RESP`（登录响应）、
`MMKV`（键名含 token 的值）、`SP[*.xml]`（配置里的残留）。

抓包补充：包里有 **OkHttp `CertificatePinner`**（`sha256/`、`Certificate pinning failure!`），
所以 `mitmproxy` 很可能被 pinning 挡住；要么先用 Frida 关掉 pinner，要么直接走上面①/③。

## 四、更省事的另一条：扫码（文案已证实服务端支持）

`扫码登录电脑后台` 这条串说明：**服务端支持「PC 起票 → 手机已登录 App 扫码 → PC 获得登录态」**。
这条路不需要密码、不需要 root、不需要抓包：

```bash
python3 client/login_alt.py --qr --out /tmp/qr.png    # 起票 + 出二维码
python3 client/login_alt.py --qr --poll               # 轮询到 LOGIN_DONE，token 落 ~/.lepao/token.json
```

前提是扫码状态轮询的方法名要探到（明文池里只有状态常量、没有方法名，`login_alt.py` 备了 6 个候选）。

## 五、拿到 token 之后的验证顺序

```bash
# 1) token 是否有效（101=失效，其它=有效）
python3 client/lepao_client.py --school 837 --once --uid <UID> --token <TOKEN> --dry-run

# 2) 学校认领（若 token 已带 school_id，可跳过）
python3 client/discover_school.py --student <学号> --password '<密码>'

# 3) 真发一条
LEPAO_UID=<UID> LEPAO_TOKEN=<TOKEN> python3 client/lepao_client.py --school hbsm --once
```

## 六、为什么这条路对「更多学校」同样成立

`token` 是**全局凭证**（`uid + access_token`），`school_id` 只决定「往哪所学校交」。
所以：**任何学校**只要用第三方登录进去过，把 token 取出来一次，就能用同一套 `stopRunV278`
给该校提交，只换 `school_id`。这也是 `schools.json` 存在的意义。

## 七、仍需真机才能确认的三点

1. 你的包名/版本是否也是 `4.3.1`（`frida_token.js` 里的类名按 4.3.1 写）；
2. token 是否被 MMKV `cryptKey` 加密（若 `strings` 读不出明文，改用 Frida 路径 ③）；
3. 扫码轮询方法名（候选表 6 个，探到即可）。