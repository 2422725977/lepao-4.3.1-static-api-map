# 10 可跑的跑步链路：从「能发请求」到「一次完整跑」

`client/` 现在是一条完整、可 dry-run、可 `--once` 真发的链路。本文说明每一步在做什么、
字段为什么长这样，以及和上游实现的差异。

## 一、文件分工

| 文件 | 职责 | 来源 |
|---|---|---|
| [`client/protocol.py`](../client/protocol.py) | AES-128-CBC / SignMD5 / nonce / 真机指纹头 / `V3Client` | 移植自 `ctbu-lepao`（LRL-1.0） |
| [`client/track.py`](../client/track.py) | 双引擎轨迹生成、`log_data`、`step_info` | 同上，有修改（见 §五） |
| [`client/oss.py`](../client/oss.py) | `record_file` 命名仿真、OSS 表单直传 | 同上 |
| [`client/lepao_client.py`](../client/lepao_client.py) | 链路编排 + CLI | 本仓库 |
| [`client/data/真实轨迹_035明文.json`](../client/data/) | 226 点真人轨迹模板 | 同上 |

## 二、一次跑的完整顺序

```
1  WpLogin/getSchoolInfo          凭证校验（101 = token 失效，立即停）
2  Run2/beforeRunV260             拿 run_zone_id、run_line_info.point_list、time_rule_arr
3  Run/setRunZone                 选跑区（缺这步 stopRun 会判「无跑区」）
4  Run/getTimestampV278           服务端时间 → 之后所有时间戳以它为锚
5  （本地）生成轨迹 + log_data + step_info + record_file
6  WpIndex/getOssSts              STS 三件套（AccessKeyId/Secret/SecurityToken + bucket）
7  （本地→OSS）轨迹密文直传        key = Public/Upload/file/<record_file>
8  Run/stopRunV278  [flag]        业务体提交（见 §三），带回 record_id
9  Run/recordDetailV270           权威 status；status=1 才算有效，否则 5s 后重试（最多 3 次）
```

第 5 步在真实模式里用的是 `beforeRunV260` 返回的**本校打卡点**，不是模板坐标。

## 三、`stopRunV278` 业务体（逐字段为什么）

```json
{"term_id":1,"game_id":"<run_zone_id>","start_time":…,"end_time":…,"distance":2.47,
 "record_img":"","log_data":"[…]","file_img":"","is_running_area_valid":1,
 "mobileDeviceId":1,"mobileModel":1,"mobileOsVersion":1,
 "step_info":"{\"interval\":60,\"list\":[…]}","step_num":296,
 "used_time":861,"record_file":"run_record/2026-12-20/097/1797697778135-82.txt"}
```

- `game_id` 是**跑区 id**（不是游戏），与 `setRunZone` 同值；
- `start_time/end_time` 由服务端时间倒推：`end = srv_now - randint(15,75)`，`start = end - used`；
- `distance` 用**轨迹实测**的公里数（保留 2 位），不要拿目标值硬填；
- `log_data` 是字符串化的数组，每项 `{latitude,longitude,longtitude,point_id,time,distance}`：
  `longitude/longtitude` 双拼写必须都在（真机 quirk），`distance` 是首次通过时的**累计公里**，
  小于 0.005km 时给字符串 `"0.0"`（真人 035 实证）；
- `step_info` 桶间隔 60s，桶数 `used//60+1`，总量落在 180~360；
- `record_file` 与 OSS 的 key 差一个 `Public/Upload/file/` 前缀，两者都要给。

## 四、两个引擎

| 引擎 | 触发 | 形态 | 适用 |
|---|---|---|---|
| `template`（默认） | 有/无打卡点都能跑 | 真人 226 点模板做 ENU 相似变换（相位对齐+尺度+旋转）+ GPS 噪声，保留真实 `s/b/c` 序列 | 打卡点与模板几何接近时最像真人 |
| `math` | `--engine math --distance-km 3` | 按打卡点建环、多圈加密、速度模型 + 首次过点减速 | 打卡点散布全校时**保证每个点都被经过** |

## 五、相对上游的修改（LRL-1.0 要求标注）

1. **锚点对齐**：上游 `src_ring` 取 `tpl[:n]`（模板开头几个点几乎重合），锚点环对不齐、
   尺度会塌；改为按 `len(tpl)//n` 等距抽样，复验 `scale=1.0`、锚点偏差 0.8~4.0m。
2. **打卡减速**：上游每个轨迹点都掷一次「≤14m 减速」骰子，路线贴着打卡点走时平均速度被
   压到 1.8 m/s（3km 要 25 分钟，时序不可信）；改为**首次**经过每个点才减速，均速回到
   2.7~2.9 m/s。
3. **`build_step_info`**：总量收敛改为循环修正，稳定落在 180~360。
4. 模板路径写死到 `client/data/`，去掉了 PyInstaller 探测分支。
5. 新增 `TRK` / `REC` 名字对象，`pipeline` 式调用可直用。

声明块原样保留（`client/track.py`、`client/oss.py` 头部），另见
[`client/LICENSE-NOTICE.md`](../client/LICENSE-NOTICE.md)。

## 六、自测（不连账号）

```bash
python3 client/lepao_client.py --print-stats          # 生成一条轨迹 + 统计
python3 client/lepao_client.py --dry-run              # 7 个调用的完整计划
python3 client/lepao_client.py --dry-run --engine math --distance-km 3
```

实测（seed 7）：`engine=template 点=226 距离=2.45km 用时=683s 打卡=6`；
`engine=math 点=304 距离=2.36km 用时=861s 打卡=6/6`；
轨迹密文 `AES→b64` 解回与原 JSON 完全一致（21KB 密文）。

## 七、真发还差什么

| 项 | 状态 |
|---|---|
| uid / token / school_id | 需要账号（`LEPAO_*` 环境变量） |
| 出口代理 | 必须与抓号同一条链（`LEPAO_PROXY`），直连 101 |
| 三个密钥 | `LEPAO_AES_KEY/IV/SIGN_KEY`，仓库里是 `{{SECRET_*}}` 占位符 |
| OSS bucket | 从 `getOssSts` 响应取；缺省回落 `lptiyu-data` |
| 反作弊接口（`simVerify`/`checkUserDevice`） | APK 侧存在，主链路未调用；若服务端强校验需另接 |