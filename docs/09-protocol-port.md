# 09 协议落地：本仓库 ↔ 私有仓 `ctbu-lepao` 的移植说明

本仓库原本只做 4.3.1 APK 的静态地图（接口/链路/参数），加密与签名留了 TODO。
本轮换路线：**不碰 APK 的 VMP，直接采用已验证的小程序协议实现**，把三处 TODO 一次填完。

## 一、来源与分工

| 内容 | 来源 | 状态 |
|---|---|---|
| 接口清单、参数键、跑步链路、模块划分 | 本仓库（4.3.1 APK 静态） | 【观察】字符串/表结构可复现 |
| AES-128-CBC、SignMD5、nonce、真机请求头 | 私有仓 `ctbu-lepao` → `lepaorun/lepao/{crypto,transport,v3api}.py`（其自述：小程序 wxapkg 反编译 + 2026-09-07 安卓真机逐字节验证） | 【外部参考】已在对方仓库被验证 |
| 移植落地 | 本仓库 `client/protocol.py`、`client/lepao_client.py` | 【观察】本地单测通过 |

## 二、算法（已移植，`client/protocol.py`）

```python
AES:  AES-128-CBC + PKCS7 → base64        key/iv 各 16B
sign: "".join(f"{k}{v}" for k in sorted(params)) + secret → md5 hex
nonce: 6 位十进制随机（1e6..2e6 取后 6 位）
线上体: ostype=5&data=<AES(json(p))>          # form-urlencoded
p = 公共参数(uid, token, school_id, term_id, course_id, class_id, student_num, card_id)
  + timestamp(秒), version=1, nonce, ostype=5
  + 业务参数
  + sign
```

真机请求头（顺序固定、全小写）：`content-length` → `content-type` → (`flag`) →
`charset: utf-8` → `referer` → `user-agent` → `accept-encoding`；
`loginByCode` 与 `stopRunV278` 额外带 `flag: [object Boolean]`。
`referer = https://servicewechat.com/wxf94c4ddb63d87ede/32/page-frame.html`。

## 三、链路（真机顺序，`client/lepao_client.py`）

```
WpLogin/getSchoolInfo        凭证校验（101 = token 失效）
Run2/beforeRunV260           跑区/打卡点/时间规则
Run/setRunZone               选跑区（run_zone_id）
Run/getTimestampV278         服务端时间（客户端时间不可信）
WpIndex/getOssSts            OSS 临时凭证（是 STS，不是 policy）
Run/stopRunV278  [flag]      提交轨迹引用 + 概要
Run/recordDetailV270         权威 status
```

要点（来自对方仓库的实证记录，直接采用）：

1. **出口同态**：会话接口与登录时的出口必须同一条代理链（mitm→Clash），
   同 token 直连一律 101；所以 `LEPAO_PROXY` 是常态配置，不是例外开关。
2. **鉴权**：无状态 token 门，`PHPSESSID` 无关；门后业务层信任 `uid` 参数（读面 IDOR 已实证）。
3. **`stopRunV278` 的 `flag` 头**是小程序 `String(Boolean)` 缺陷产物，缺了会被业务层区分。
4. OSS 走 STS 直传，object key 前缀由 STS 响应决定。

## 四、自测结果

```
$ python3 client/lepao_client.py --print-stats
{"distance_m": 746.7, "duration_s": 299.0, "pace_s_per_km": 400.4, "splits": 7}
[dry-run] /v3/api.php/WpLogin/getSchoolInfo ...
... 7 个调用（dry-run，未发出请求）

$ LEPAO_AES_KEY=... LEPAO_AES_IV=... LEPAO_SIGN_KEY=... python3 - <<'PY'
sign  与独立构造的 md5 逐字节一致 : True
AES 加密→解密 往返一致（含中文） : True
nonce 长度 = 6 : True
```

## 五、与 4.3.1 APK 的差异（保持记录）

| 项 | 小程序协议 | 4.3.1 APK |
|---|---|---|
| 载荷加密 | AES-128-CBC（本文件实现） | `ivmp` VMP 容器（静态无 key） |
| 宿主 | `api2.lptiyu.com` | 同域 + `goapi.runmefit.cn` 新网关 |
| `app_version` | `version=1`（协议内字段） | `app_version=4.3.1` 头字段 |
| 反作弊接口 | `Run2/simVerify` 等（APK 侧可见） | 同族接口，参数更多 |

⇒ 结论：**跑步主链路可以用小程序协议一比一跑通**；APK 独有的反作弊接口
（`checkUserDevice`/`simVerify`/`faceVerify`）属于服务端策略层，不在协议必需集里。

## 六、使用

```bash
pip install pycryptodome
export LEPAO_AES_KEY=... LEPAO_AES_IV=... LEPAO_SIGN_KEY=...   # 或使用仓库内占位符
export LEPAO_UID=... LEPAO_TOKEN=... LEPAO_SCHOOL_ID=...
export LEPAO_PROXY=127.0.0.1:8081          # 与抓号时的出口一致

python3 client/lepao_client.py --print-stats          # 计划预览
python3 client/lepao_client.py --once --pace 3        # 真实跑一次
```

> 密钥类字段在本仓库以占位符形式出现（`{{SECRET_*}}`），运行前由环境变量注入。