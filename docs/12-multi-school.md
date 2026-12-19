# 12 多校适配：把「某校能跑」变成「换所学校也能跑」

用户目标从「重庆工商大学」改成「湖北商贸学院 + 更多学校」，所以实现重心从
「一次性脚本」改成**学校档案 + 现场认领**。

## 一、同平台上换学校，真正会变的东西只有 4 个

「校园乐跑（lptiyu）」是一套多租户后端，学校在协议里就是一个 `school_id`：

| 变量 | 是否随学校变 | 说明 |
|---|---|---|
| `school_id` | **必变** | 登录/跑区/成绩/记录全挂它，是学校主键 |
| `host` | 可能变 | 多数 `api3.lptiyu.com`；个别校区 `api2`（当前 504）或独立域名 |
| 小程序 `appid` | 可能变 | 只影响 `Referer: servicewechat.com/{appid}/13/...` 指纹头，不改协议 |
| AES/SIGN 密钥 | **同版本不变** | 同平台同构建，密钥是包里的常量，不按学校分 |

⇒ 只要 `school_id` 对，其余全对；`school_id` 错了，`stopRun` 一定判无效（跑区都不给你）。

## 二、档案化：`client/schools.py` + `client/schools.json`

```python
from schools import registry
prof = registry.resolve(school="hbsm")      # 或 registry.resolve(school_id=837)
prof.host, prof.school_id, prof.referer, prof.distance_km, prof.keys()
```

`SchoolProfile` 字段：`slug / name / school_id / host / base / h5_base / appid /
referer_tpl / term_id / distance_km / aes_key / aes_iv / sign_key / verified / notes`。

- 密钥留空 = 用 `protocol.py` 的默认值（同平台通用）；异平台才填；
- `verified=True` 只给「已用真实账号跑通过」的档案，避免把猜的当成的；
- 命令行用法：

```bash
python3 client/lepao_client.py --school hbsm --dry-run
python3 client/lepao_client.py --school hbsm --once --uid U --token T
python3 client/schools.py --list
python3 client/schools.py --add 1234 --slug somecollege --name 某某学院
```

`--school` 只提供**默认值**；命令行显式给的 `--host / --school-id` 永远优先（临时试别的校区用）。

## 三、没收录的学校怎么「认领」：`client/discover_school.py`

原理：H5 登录在校验密码前先按 `school_id + student_num` 查学籍，只有正确学校才回
`status=1`，错的统一回 `学号或密码输入有误，请重新输入` ⇒ **用真实账号扫 id 即可认领**。

```bash
# 全量扫（1..3000，命中即停）
python3 client/discover_school.py --student 2023xxxx --password '****'

# 限定范围 / 并发 / 指定档案名
python3 client/discover_school.py --student ... --password ... --ids 1-500 --workers 3
python3 client/discover_school.py --student ... --password ... --name 湖北商贸学院 --slug hbsm

# 结果落盘便于复查（每次请求一行）
python3 client/discover_school.py --student ... --password ... --ids 1-2000 --json /tmp/scan.jsonl
```

命中后会：写 `schools.json` → 立刻跑 `session_check()`（`Index/checkLogin`、
`Report/getStudentScore`、`Offline/index`）确认账号在这所学校真的能读数据。

成本：每候选要过一次验证码，实测 ~0.4s/次 ⇒ 2000 个约 13 分钟；H5 无锁定（5 连错不封），
并发 3 可用但没必要再高。

实测（假账号，`--ids 1-3`）：

```
候选 3 个 school_id，workers=1
没有命中：…
{"school_id": 1, "status": 0, "info": "学号或密码输入有误，请重新输入"}
{"school_id": 2, "status": 0, "info": "学号或密码输入有误，请重新输入"}
{"school_id": 3, "status": 0, "info": "学号或密码输入有误，请重新输入"}
```

## 四、认领完还差 token：学校无关，卡在 v3 口令登录

`school_id` 解决的是「这所学校认不认你」，token 解决的是「这次请求是谁」。
当前两条路：

1. **H5 登录**（学号+密码+验证码，实测可用）→ 只有 `PHPSESSID`，能读
   `Run/getRecord`、`Report/getStudentScore`，但 H5 应用里没有 `Run/beforeRun*` /
   `Run/stopRun*`（实测 404）⇒ 提交不了成绩；
2. **v3 `WpLogin/loginByPwd`** → 方法存在（空参 `参数错误`），键名未知（已试 60+ 组合）。
   拿到真账号后，命中时错误串会从 `参数错误` 变成 `密码错误`，据此收敛。

⇒ 适配任意学校时，token 这一步是**一次性**的（拿到过一次 `access_token` 就能用同一套
`stopRunV278` 给所有同平台学校发，只换 `school_id`）。

## 五、异平台怎么判断（湖北商贸学院可能不是这一家）

同一所学校的「校园跑」可能来自不同厂商，协议完全不同。判断清单：

| 检查 | 同平台（lptiyu） | 异平台 |
|---|---|---|
| `api3.lptiyu.com/v3/api.php/WpLogin/getSchoolInfo` 是否回 JSON | 回 `{"status":0,...}` | 404 / 域名不存在 |
| H5 `index/Login/getToken` | `{"status":1,"code":...}` | 404 |
| 抓包域名 | `api3.lptiyu.com` | 其它（如 `goapi.runmefit.cn` = 步道乐跑） |
| 加密体 | `ostype=5&data=<AES-CBC b64>` + `sign` | 各不相同 |

`client/lepao_client.py` 里的 `GATEWAYS` 已列了几个已知入口（`prod_api` /
`prod_web` / `prod_new`=步道乐跑），换平台时先跑 `login.py --probe` 看哪条通道活。

## 六、适配一所新学校的标准流程

```bash
# 1. 通道探测（不需要账号）
python3 client/login.py --probe

# 2. 认领 school_id（需要账号；有目标校账号就能一步到位）
python3 client/discover_school.py --student <学号> --password <密码> \
        --name <校名> --slug <短名>

# 3. 确认账号侧只读数据（历史成绩）
python3 client/login.py --student <学号> --password <密码> --check

# 4. 打通 token（loginByPwd 键名 / 或抓号）
#    → 得到 uid + access_token 后：

# 5. 先 dry-run 看计划，再真发一条
python3 client/lepao_client.py --school <slug> --dry-run
LEPAO_UID=... LEPAO_TOKEN=... python3 client/lepao_client.py --school <slug> --once
```

## 七、当前档案状态

```
ctbu   id=837  重庆工商大学  verified=N  早期样板（h5api 默认值，本次确认非目标校）
hbsm   id=0    湖北商贸学院  verified=N  目标校，school_id 待认领
```

`id=0` 是占位，`discover_school.py` 命中后会就地覆盖。