# 04 跑步链路详解

把 `Run` / `Run2` / `Report` / `RunStat` / `Signin` 这一组接口按"一次真实跑步的生命周期"排出来。
接口名与参数键是【观察】；每一步的**语义**是【推断】（命名 + 配对关系 + 中文文案 + native 库佐证）；
标【外部参考】的部分来自第三方对 4.3.3 的复刻，仅做交叉验证，不作为本样本结论。

## 0. 全景时序

```
┌ 登录      Login/quickLoginV339 ─────────────► token
│           Login/getCodeV300 / h5_slipcode（极验，libgtcore.so）
├ 开跑前    Run2/beforeRunV260 ───────────────► 本次跑步的规则/打卡点/有效条件/run_id 类句柄
│           Run2/checkUserDeviceV278 ─────────► 设备校验
│           Run2/simVerify ───────────────────► SIM 校验
│           Run2/getDeviceCheckInfo ──────────► 设备指纹项
│           Run/getTimestampV278 ─────────────► 服务器时间（后续所有时间戳以此为准）
│           Run/setRunZone ───────────────────► 目标区域/打卡区（zone_id）
│           Run2/getStudentVenaPoint ─────────► 被分配的打卡网点
│           Running/applyFreeRun ─────────────►（可选）申请自由跑
├ 跑中      Run/uploadRunRecord / Run/setRunLocationRecord ─► 轨迹点（别名通道）
│           Run2/gyroscope ───────────────────► 陀螺仪采样（物理真实性）
│           Report/getOssSign ────────────────► OSS 直传凭据
│           PUT oss-cn-hangzhou.aliyuncs.com/… ► 轨迹文件直传（不走业务域名）
│           Run2/getCaptureStatus ────────────► 随机抓拍状态
│           Signin/signin ────────────────────► 打卡点签到（含 AR/二维码）
├ 收尾      Run/stopRunV278 ──────────────────► 提交：轨迹 OSS key + 距离/时长/配速
│           Run/stopFreeRunV220 ──────────────►（自由跑分支）
├ 结果      Run/recordDetailV270 ─────────────► 本次是否有效、无效原因
│           Run/runScore ─────────────────────► 单次分
│           RunStat/getMyTermScore ───────────► 学期累计
│           Run/getRank / Run/getTotalRank ───► 排名
├ 争议      Run/addRunComplain ───────────────► 申诉（H5: lerun.lptiyu.com/index.php/user/appeal.html）
│           Run2/reportCheating ──────────────► 客户端上报作弊
└ 复核      Run2/faceVerify / getCaptureStatus / getZfbFaceVerifyRecord
```

## 1. `Run2/beforeRunV260` — 开跑会话（最关键的一步）

【推断】它不是"开始计时"，而是**把本次跑步的服务端契约取回来**：规则、打卡点集合、配速阈值、
是否要求人脸、抓拍概率、OSS 桶与路径模板。理由：

- 它与 `Run/stopRunV278` 成对，且版本号（V260）比其余跑步接口更低 ⇒ 先定型、后扩展。
- 中文串里有"数据库里面存的数目不一样，则重新分配打卡点"、"乐跑预约"、"不在范围不能打卡"，
  这类参数必须在开跑前拿到本地。
- `Run2/getStudentVenaPoint` 单独存在 ⇒ 打卡点集合也走独立接口，`beforeRun` 里更可能是**规则**而非全量点位。

客户端要注意：**开跑前不请求它，后续 `stopRun` 大概率被判无效**（缺服务端下发的 run 句柄/规则快照）。

## 2. 时间基准：`Run/getTimestampV278`

【推断】返回服务器毫秒时间戳，客户端在整个跑步过程中用它做时间轴（而不是 `System.currentTimeMillis()`）。
字符串表里 `timestamp` 出现 26 次、`startTime` 20 次、`endTime` 7 次，符合"起止时间都要服务端对齐"的设计。
典型校验：`stopRun` 的时长与 `timestamp(now) - timestamp(start)` 的偏差超阈值 ⇒ 无效。

## 3. 轨迹存储：OSS 直传（`Report/getOssSign` + 阿里云）

【观察】样本字符串里有 `oss-cn-hangzhou.aliyuncs.com`，接口是 `Report/getOssSign`。

【推断】流程：
1. 客户端 `Report/getOssSign` 取签名（两种形态之一：STS 临时凭据，或 policy+签名直传表单）；
2. 客户端把轨迹文件（JSON/压缩包）`PUT`/`POST` 到 OSS，拿到 object key；
3. 只把 **key** 交给 `Run/stopRunV278`，业务服务器再去 OSS 拉文件做校验。

这样设计的意义：轨迹文件体积大（每秒一点），不能走 `api.php`；同时服务端校验的是**上传后的原始文件**，
客户端无法在提交后再改。

【外部参考】第三方 4.3.3 复刻用的是 `report/getOssSts` + policy + `HMAC-SHA1` 计算的 multipart 表单，
本版本接口名不同（`getOssSign`），返回结构很可能同源。**升级到 4.3.x 其它小版本时必须重新对表。**

## 4. 结束提交：`Run/stopRunV278`

【推断】请求体至少含：`record_id`(3 处)、`distance`(23)、`pace`(2)、`steps`(4)/`step_num`(3)、
`startTime`/`endTime`、`points`(22)/`track`(34)/`path`(258)、`sport_type`(1)、`run_type`(3)、
`zone_id`(1)、`oss_key`（推断，未在字符串表直接命中，可能拼在 path 里）。

`stopRun` 之后不要立刻认为成功——真正的判定在 `Run/recordDetailV270` 或 `Run/runScore` 里，
返回里通常有 `is_valid`(2 处) 与原因码。

## 5. 成绩判定链（服务端规则，客户端只能读到结果）

中文文案给出了规则面的关键约束【观察】：

| 文案 | 含义 |
|---|---|
| `设备异常，可继续跑步，本次跑步无须打卡，满足其他规则即可算有效成绩` | 设备校验失败时降级为"免打卡"，但仍算成绩 |
| `不在范围不能打卡` / `成功打卡的点 loggedRegions` | 打卡必须落在打卡点半径内，本地记录 `loggedRegions` |
| `分段100m配速 s` | 以 **100m 为单位**计算分段配速，用于识别匀速作弊 |
| `数据库里面存的数目不一样，则重新分配打卡点` | 打卡点数量与本地不一致时重新拉取 |
| `人脸识别验证通过后…` / `人脸验证失败…成绩可能无效` | 人脸是成绩有效性的一个因子 |
| `乐跑预约` / `乐跑榜` / `乐跑规则` / `乐跑须知` / `乐跑成绩` | 产品面命名 |

⇒ 判定维度：**距离/时长合理性 + 100m 分段配速分布 + 打卡点覆盖率 + 设备指纹 + 人脸 + 抓拍**。
任何"伪造数据"要过这一关，必须同时满足：时间轴由服务端时间锚定、分段配速有自然波动、
打卡点按真实地理顺序落在半径内、设备与账号一致、必要时过人脸。这是这条链真正的门槛，不在传输层。

## 6. 反作弊面清单（接口 ↔ 证据）

| 机制 | 接口 | 旁证 |
|---|---|---|
| 设备一致性 | `Run2/checkUserDeviceV278`、`Run2/getDeviceCheckInfo`、`Run2/addUserRelDevice` | `libdevInfo.so`、`libsecsdk.so` |
| SIM/多开 | `Run2/simVerify` | 名 |
| 物理真实性 | `Run2/gyroscope` | 名 + `sensor` 19 处 |
| 随机抓拍 | `Run2/getCaptureStatus` | 名；文案"抓拍" |
| 人脸 | `Run2/faceVerify`、`Run2/addSchFaceInfo`、`Run2/getZfbFaceVerifyRecord`、`Run2/updateZfbStatus` | 文案"人脸注册/人脸识别打卡成功"；支付宝人脸渠道 |
| 滑动验证 | `Run2/checkSlipCode`、`Login/h5_slipcode` | `libgtcore.so`（极验） |
| 第三方设备画像 | `Run/getDeepknowInfo`、`Run/getGeeInfo` | 名 |
| 客户端举报 | `Run2/reportCheating` | 名 |
| 二次口令 | `Run2/checkUserPassword` | 名 |
| 范围/区域 | `Run/setRunZone`、`Signin/setRunArea` | `zone_id`、文案"不在范围不能打卡" |

## 7. 写客户端要实现的最小闭环

1. 登录 → 拿 `token`（`quickLoginV339`，或走 `getCodeV300` 全流程）；
2. `beforeRunV260` 取规则与 run 句柄（**别跳**）；
3. `getTimestampV278` 校准时间基准，全流程以它推时间；
4. 采样（1Hz 左右的点 + 100m 分段统计），本地算 `distance/pace/steps`；
5. `getOssSign` → 轨迹文件直传 OSS → 记 key；
6. `stopRunV278` 提交；失败用指数退避重试（幂等键用 run 句柄，别重复提交）；
7. `recordDetailV270` 读判定结果，`is_valid=false` 时读原因码，必要时 `addRunComplain`。

`client/lepao_client.py` 就是这条闭环的骨架（占位符版）：接口路径、参数键、时序都在，
加密/签名部分留 `TODO` 钩子——那部分需要真机 hook 才能定稿，见 [06-evidence.md](06-evidence.md)。

## 8. 版本差异表（4.3.1 vs 第三方复刻的 4.3.3）

| 环节 | 4.3.1（本样本，观察） | 4.3.3（外部参考） |
|---|---|---|
| OSS 凭据 | `Report/getOssSign` | `report/getOssSts` + policy + HMAC-SHA1 multipart |
| OSS 中转 | 未见 `WpIndex` 模块 | 有 `WpIndex` 相关 |
| 开跑 | `Run2/beforeRunV260` | 同 |
| 时间 | `Run/getTimestampV278` | `Run2/getTimestampV278`（模块归属不同） |
| 结束 | `Run/stopRunV278` | 同 |
| 登录 | `Login/quickLoginV339` | 同 |

模块归属在版本间会挪（同一个 action 从 `Run` 搬到 `Run2`），所以**路径必须按样本内的字符串拼**，
不要照抄别处的 path。