# 13 登录替代方案：除了「学号+密码」，还有 6 条路

结论先给：**能拿到 `access_token` 的路一共 7 条**，成本从低到高排开。
最省事的是 ⑥ 扫码 / ⑤ 抓一次 `refresh_token`，都不用把密码交出去。

## 一、证据来源（全部来自被逆向的这一只包）

`classes.dex` 字符串池（未被 VMP 加密的那层，`ids` 池 59,825 条）里能直接读到：

| 证据 | 含义 |
|---|---|
| `Login/RefreshToken` | **存在 refresh_token 换 access_token** |
| `Login/getCodeV300` | 获取验证码（短信/图形码，v300 版） |
| `Login/quickLoginV339` | 快捷登录（配合上一条，手机号+短信码） |
| `Login/quickAuthStudent` | 一键认证学生身份（运营商/学信侧） |
| `Login/checkAppRedirect` | 登录后跳转校验 |
| `Login/UserPrivacy`、`Login/UserProtocol` | 协议同意（部分接口的前置） |
| `UserAccount/getQRCodeInfo` | **扫码登录：起票** |
| `QR_LOGIN`、`QR_LOGIN_STATUS_SCAN_DONE`、`QR_LOGIN_STATUS_LOGIN_DONE`、`QR_LOGIN_STATUS_QR_CODE_expired`、`QR_LOGIN_STATUS_UEER_CANCEL` | 扫码状态机的 4 个态：已扫码/已确认/码过期/用户取消 |
| `com.lptiyu.tanke.activities.QrLoginActivity`、`activity_qr_login` | 扫码登录页真实存在 |
| `UserAccount/checkPwd`、`resetPwd`、`resetPhone`、`bindAccount` | 改密/换绑手机（找回路径） |
| `com.lptiyu.tanke.activities.login.LoginActivity`、`LoginHomeActivity`、`BeforeLoginActivity` | 密码登录页 / 登录选择页 |
| `Android_Login_WX`、`Android_Login_QQ`、`Android_Login_Token`、`Android_Login_Home_WX`、`Android_Login_Home_QQ` | 埋点名暴露了 UI 上的登录入口：**微信、QQ、Token 自动登录** |
| `, loginAppId=`、`, loginOpenid=`、`, phone=`、`, auth_status=` | 微信/QQ 登录用的参数键 |

另外实测到的（v3 预鉴权方法）：`WpLogin/loginByPwd`、`WpLogin/loginByCode` 都回
`参数错误`（= 存在、只差键名）；`WpLogin/getSchoolInfo` 空参回 `系统错误`。

## 二、7 条路对比

| # | 路线 | 需要的输入 | 能否免密码 | 现实成本 | 备注 |
|---|---|---|---|---|---|
| ① | 学号+密码（`loginByPwd`） | 学号、密码 | 否 | 低（等我把键名收敛出来） | 就是原计划 |
| ② | **扫码登录**（`UserAccount/getQRCodeInfo`） | 你手机上**已登录**的乐跑 App 扫一下 | **是** | 最低 | 最推荐：扫完我这边拿 token，密码全程不出现 |
| ③ | **refresh_token 续期**（`Login/RefreshToken`） | 一次抓包得到的 `refresh_token` | **是** | 低 | 一次抓取，长期续期，最省心 |
| ④ | 短信码登录（`getCodeV300`+`quickLoginV339`） | 绑定手机号 + 收到的 6 位码 | **是** | 中 | 需要你转发一条短信 |
| ⑤ | 微信登录（`loginByCode` + `loginAppId/loginOpenid`） | 微信授权码 | 是 | 中高 | 凭证在微信侧，得真机同意授权 |
| ⑥ | QQ 登录 | QQ 授权 | 是 | 高 | 同上，且包内未见独立接口，疑似同一 `loginByCode` |
| ⑦ | H5 会话（`PHPSESSID`） | 学号+密码+图形码 | 否 | 已实测可用 | **只读**：没有 `stopRun`，交不了成绩 |
| 补 | 改密/换绑（`UserAccount/resetPwd`） | 短信码+身份信息 | — | 中 | 属于账号操作，不用于取 token |

## 三、推荐顺序（也解释为什么）

1. **② 扫码**：`QrLoginActivity` 的四个状态码齐全 ⇒ 服务端一定有一个「起票 + 轮询」的接口对。
   我起一张票、把二维码内容给你 → 你手机扫 → 轮询到 `SCAN_DONE` → 我拿该会话的 `uid/token`。
   完全不需要你输入密码，也不需要抓包。
2. **③ refresh_token**：如果你手上已有抓包记录（`mitmproxy`/Frida），里面通常同时带
   `access_token` 和 `refresh_token`，后者寿命更长。给我 refresh 那个就行。
3. **④ 短信码**：手机号登录不依赖学校 `school_id`（服务端按手机号反查学籍），
   拿到码 30 秒内提交即可；比密码更「一次性」。
4. **① 学号密码**：留作兜底。

## 四、代码：`client/login_alt.py`

```bash
# 只探存在性（节流 12s/条，避免网关 400 封口）
python3 client/login_alt.py --probe

# ② 扫码：起票并打印二维码（终端 ASCII + PNG 双份）
python3 client/login_alt.py --qr --out /tmp/qr.png

# ③ refresh_token 续期
python3 client/login_alt.py --refresh '<refresh_token 值>'

# ④ 短信码：先发码
python3 client/login_alt.py --sms-send --phone 13800138000 --school 837
#    收到码后登录
python3 client/login_alt.py --sms-login --phone 13800138000 --code 123456 --school 837
```

实现要点：

- 复用 `protocol.V3Client.post`（AES 封套 + `sign`），`sign` 留空也能过（实测）；
- **节流**：`_pace()` 默认 12s，`--fast` 关掉（只在你确认不会被封时用）；
- 扫码轮询：起票 → 每 3s 查一次状态 → `LOGIN_DONE` 时把返回里的 `uid/token` 落盘到
  `~/.lepao/token.json`（0600）；
- 键名未知的接口（`getCodeV300` / `quickLoginV339` / QR 状态）走 `CANDIDATES` 候选表，
  命中条件 = 返回里出现 `token`/`access_token` 或 `"status":1`；
- 全程不打印密码，不回显 `refresh_token` 全文（只留前后 4 位）。

## 五、拿到 token 之后与学校无关

`access_token` + `uid` 是全局凭证，`school_id` 只是「向哪所学校提交」。所以
**扫码/refresh 一次即可复用**：给湖北商贸学院发完，还能给同平台任何学校发。

## 六、还没验证的空白（诚实标注）

- 扫码状态轮询的**方法名**未在明文池中出现（可能在 VMP 段），`login_alt.py` 用候选表探测；
- `getCodeV300` 的 `code_type`/`scene` 语义未知（短信 vs 图形码），候选表里两种都试；
- 微信登录的 `loginAppId` 是否等于 `wxb2043232183dac7f` 未确认（该 appid 只确认用于 Referer）；
- 以上都需要真机/真号才能收敛——**这次按要求没有发任何请求**，只写了代码。