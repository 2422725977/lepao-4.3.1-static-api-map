# 11 登录通道实测：H5 学号+密码可用，v3 口令方法存在但参数未知

2026-12-19/20 凌晨在本机实测（出口正常，`www.lptiyu.com` 200）。

## 一、主 API 在 `api3`，不是 `api2`

| 主机 | 结果 |
|---|---|
| `api2.lptiyu.com` | **504**（`Server: ADAS`、`X-Upstream-Status: 504`，上游没挂） |
| `api3.lptiyu.com` | **200**，`/v3/api.php/WpLogin/getSchoolInfo` 返回真 JSON |
| `lptiyu.com` / `www` | 200（官网页），无 api 路由 |

⇒ `client/protocol.py` 的 `host` 默认值应从 `api2` 改成 `api3`（`V3Client(..., host="api3.lptiyu.com")`）。

封套正确性验证（假 uid/token）：

```
WpLogin/getSchoolInfo      → {"status":0,"info":"系统错误"}      # 解开了，业务层报错
Run/getTimestampV278       → {"status":101,"info":"登录信息失效，请重新登录"}
```

⇒ AES-128-CBC + `ostype=5` + `data=` 这层是对的，缺的只是有效 token。

## 二、H5 登录链完整可用（不需要微信）

`https://api3.lptiyu.com/bdlp_h5_fitness_test/public/index.php`

```
GET  index/Login/getToken                       → {"status":1,"code":"<v-token>"}
GET  index/Login/verify?token=&random=<ms>       → 200 image/png（实测 1.6~1.8KB，200x62）
POST index/Login/login {school_id,student_num,password,verify,login_type:2,token}
```

- 验证码是 4 位数字，`ddddocr` 一次就中（实测读出 `1445`，服务端没报「验证码错误」）；
- 假账号返回 `{"status":0,"info":"学号或密码输入有误，请重新输入","data":[]}` ⇒ **链路本身没问题，只差真账号**；
- 每次 `verify` 都轮换 `PHPSESSID`，客户端必须始终带最新的 Cookie；
- 错误串两条可区分阶段：`验证码错误` / `学号或密码输入有误，请重新输入`。

## 三、H5 只有只读接口，提交跑步仍在 v3

H5 侧探测结果（未登录状态下）：

| 方法 | 状态 |
|---|---|
| `Index/index`、`Index/checkLogin`、`Run/getRecord`、`Report/getStudentScore` | 200 JSON「登录信息失效」= 方法存在 |
| `Login/getToken` | 200 |
| `Login/verify`、`Login/login` | 200 |
| `Run/beforeRun*`、`Run/stopRun*`、`Run/getRunZone`、`Run/getRunLine`、`Login/h5_slipcode`、`Login/quickLoginV339`、`Login/getCodeV300`、`Login/quickAuthStudent`、`Login/getSchoolInfo`、`Login/user_privacy`、`Index/getUserInfo` | **404**（ThinkPHP 错误页）= H5 应用里没这些方法 |

⇒ H5 session 拿不到 token，也提交不了成绩。它只能用来确认账号密码正确、拉 `Run/getRecord` 历史。

## 四、v3 口令登录方法存在（`WpLogin/loginByPwd`），卡在参数名

```
WpLogin/loginByPwd  → {"status":0,"info":"参数错误"}      # 方法实现了
WpLogin/loginByCode → {"status":0,"info":"参数错误"}      # 同上（等微信 code）
```

已试过 60+ 种组合（`password/pwd/passwd/pass_word/user_pwd/login_pwd/stu_pwd/student_pwd/password_md5` ×
`verify/token/code/v_token/checkCode/uuid` × `studentNum/schoolId/stuNo` × `flag` 头有无），
全部仍 `参数错误` ⇒ 需要的键名不在这批里，等真账号到手后再做定向试（有真账号时返回会变成
`密码错误`，可据此判定键名已命中）。

## 五、下一步（拿到学号+密码后）

1. `python3 client/login.py --student <学号> --password <密码> --check`
   → 确认 H5 登录成功、`Run/getRecord` 能拉到历史（证明账号有效）；
2. 用同一账号对 `WpLogin/loginByPwd` 做参数名定向爆破（凭「密码错误」反馈收敛）；
3. 一旦拿到 `access_token + uid`，`stopRunV278` 就能真发，再由 `recordDetailV270` 的
   `status` 判定成绩是否入账（`1` 有效）。

工具已在仓库：`client/login.py`（`--probe` 只探测、`--student/--password/--verify/--check` 登录），
验证码默认 `ddddocr`，也可 `--captcha-out` 存图人工填 `--verify`。
## 限流（实测，2026-12-21 补）

同一个出口对 `api3.lptiyu.com/v3/api.php` 有**短时突发封禁**：

| 行为 | 结果 |
|---|---|
| 单发 `WpLogin/getSchoolInfo`（空参） | `{"status":0,"info":"系统错误"}` |
| 连发 ≥5 条（间隔 3s 也算） | 之后**全部** `400` + `nginx/1.22.1` 纯 HTML（不是 JSON，`V3Error(400)`） |
| 静默 ~45~60s 再发单条 | 恢复 200/JSON |

⇒ 结论：
1. `400` 不等于「方法不存在」，是**网关封口**；方法存在性判断只能等限流窗口过去单发；
2. 批量探测（discover/枚举）必须 `≥10s/req` 且 4 条停一轮，否则整轮数据全废；
3. `discover_school.py --workers` 走的是 H5 站（`/index.php`），不受这条封禁影响（实测 3 连发正常），
   但 v3 侧脚本一律要加节流。
