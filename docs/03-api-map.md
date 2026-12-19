# 03 接口地图：332 个业务接口 / 60 个模块

数据源：`string_ids` 精确解析 + `string_data` 结构扫描得到的 36.6 万条字符串（去重 26.3 万），
按整串精确匹配 `^[A-Z][A-Za-z0-9]{1,20}/[a-z][A-Za-z0-9_]{1,45}(V\d{2,3})?$` 得到。
全量见 [data/endpoints.csv](../data/endpoints.csv)、[data/modules_table.md](../data/modules_table.md)。

> 为什么必须整串匹配：早期用 `module/action` 正则从字节流里抠，得到 1,647 条"接口"，
> 其中大量是 `Lcom/lptiyu/...` 类描述符被截断的碎片（`ALcom`、`BLandroidx`）。
> 换成"结构化取串 + 整串精确匹配"后才收敛到 **346 条命中**，其中 332 条是乐跑业务接口、
> 14 条是穿山甲 SDK 的类路径伪命中（`Zeus/*_pangle`，已单独列在
> [data/non_business_matches.json](../data/non_business_matches.json)）。

## 1. 路由与网关【观察】

样本内可提取的 URL 共 305 条，其中 32 条属于乐跑自己的网关：

```
https://api2.lptiyu.com/v3/api.php/<Module>/<action>     主业务网关（生产）
https://api.lptiyu.com/v3/index.php/<Module>/<action>    WEB 侧/二段路由
https://goapi.runmefit.cn/api                            新版网关（runmefit 品牌）
https://www.runmefit.cn/api
https://pre-api.lptiyu.com / https://test-api.lptiyu.com 预发/测试
https://dev.lptiyu.com / https://test.lptiyu.com
https://lerun.lptiyu.com/index.php/user/appeal.html      申诉 H5
http://test.runmefit.cn:8070/api                         测试网关（明文 HTTP）
```

所以一个接口的完整地址是：

```
POST https://api2.lptiyu.com/v3/api.php/Run/stopRunV278
```

`Module/action` 直接就是 URL path 的最后两段——**没有 REST 化的资源/动词**，
全部是 `api.php` 下的 action 分发。这一点对写客户端很关键：路径即接口名。

`V\d{2,3}` 后缀是版本化手法（`V220`/`V260`/`V270`/`V278`/`V300`/`V330`），
同族接口并存，说明服务端保留了旧版兼容；本样本里跑步链路用的是 `V260`/`V278`/`V270`。

## 2. 请求信封【推断（字符串证据充分）】

字符串表里同时出现：`ostype`(1)、`data`、`token`(75 处)、`sign`(20)、`md5`(38)、
`iv`(246)、`app_version`(10)、`device_id`(6)、`timestamp`(26)，以及 `4.3.0.299`。

⇒ 典型形态是：业务参数 JSON → 对称加密 → 放进 `data` 字段 → 外层用
`token + timestamp + app_version + ostype + ...` 排序后取摘要做 `sign`。

具体算法（AES-128-CBC/PKCS7 + Base64，`ostype=5` 表示 Android，签名用 MD5 排序拼接）
来自**外部参考实现**（第三方对同款 App 的复刻），不在本样本的可读字节里，
本仓库不作为已核实结论，见 [06-evidence.md](06-evidence.md) 的"未核实"表。
要确认这条，只能在真机上 hook 加密入口抓 key/iv——本轮没有跑通模拟器。

## 3. 模块分布（60 个业务模块）

| 模块 | 数 | 模块 | 数 | 模块 | 数 |
|---|---|---|---|---|---|
| `Run` | 13 | `Run2` | 17 | `RunStat` | 3 |
| `Running` | 1 | `RunningData` | 2 | `RunActivity` | 2 |
| `Report` | 2 | `Signin` | 4 | `StudentSignin2` | 2 |
| `TeacherSignin` | 3 | `TeacherSignin2` | 9 | `FitnessTest` | 6 |
| `SmartCup` | 10 | `Robot` | 11 | `Rule` | 1 |
| `Login` | 5 | `User` | 13 | `UserAccount` | 6 |
| `Points` | 1 | `UserPoint` | 2 | `UserRank` | 1 |
| `Video` | 19 | `Statuses` | 21 | `StudentClub` | 15 |
| `TeacherCourse2` | 12 | `StudentCourse2` | 5 | `CourseStatuses2` | 11 |
| `Zeus`※ | 14 | `Message` | 7 | `Answer` | 8 |

※ `Zeus/*_pangle` 是穿山甲 SDK 动态加载组件的类路径串（`init_pangle`/`so_pangle`/`load_pangle`…），
在本文件里以合法 DEX 串存在，但不是乐跑的服务端接口，故不计入 332 条业务接口。

（完整 60 业务模块表见 [data/modules_table.md](../data/modules_table.md)，CSV 可直查。）

## 4. 跑步面：与"交跑步数据"直接相关的 34 个接口

### 4.1 会话与开跑

| 接口 | 作用【推断】 | 证据 |
|---|---|---|
| `Login/quickLoginV339` | 免密/快捷登录，拿 token | 名 + `token` 75 处 |
| `Login/getCodeV300` | 取验证码 | 名 |
| `Login/h5_slipcode` + `Run2/checkSlipCode` | 极验滑动验证（`libgtcore.so`） | 名 + native 库 |
| `UserAccount/*`(6) | 账号绑定/换绑 | 名 |
| `Run2/beforeRunV260` | **开跑前的会话初始化**：下发本次跑步的规则、打卡点、有效条件 | 版本后缀 + `Run/stopRunV278` 配对 |
| `Run2/checkUserDeviceV278` | 设备合法性校验（一台设备一号？） | 名 + `libdevInfo.so` |
| `Run2/getDeviceCheckInfo` | 取设备指纹/检查项 | 名 |
| `Run2/simVerify` | SIM 卡校验（防虚拟号/多开） | 名 |
| `Run/getTimestampV278` | **服务器时间**（客户端时间不可信） | 名 + `timestamp` 26 处 |
| `Report/getOssSign` | **OSS 直传签名** | 名 + `oss-cn-hangzhou.aliyuncs.com` |

### 4.2 过程数据

| 接口 | 作用【推断】 |
|---|---|
| `Run/uploadRunRecord` | 分段/轨迹点上传（非 OSS 通道） |
| `Run/setRunLocationRecord` | 位置点记录落库 |
| `Run/setRunZone` | 设置本次跑步的目标区域/打卡区（`zone_id`） |
| `Run2/gyroscope` | 陀螺仪采样补传（验证"真在跑"的物理证据） |
| `Run2/getCaptureStatus` | 查询抓拍状态（跑步中随机抓拍） |
| `Signin/getSinginListV278` / `Signin/signin` / `Signin/setRunArea` / `Signin/getSigninLog` | 打卡点签到（含 AR/二维码） |
| `Run2/getStudentVenaPoint` / `Run2/getVenaPointInfo` | 取本人负责/被分配的打卡点（"vena" 疑为"vein/脉络"缩写，实为打卡网点） |

### 4.3 收尾与成绩

| 接口 | 作用【推断】 |
|---|---|
| `Run/stopRunV278` | **结束跑步并提交**（轨迹引用 + 距离/时长/配速摘要） |
| `Run/stopFreeRunV220` | 自由跑（不计入成绩）结束 |
| `Running/applyFreeRun` | 申请自由跑 |
| `Run/recordDetailV270` | 单次记录详情（含是否有效、被判定的原因） |
| `Run/runScore` | 单次成绩分 |
| `Run/getRank` / `Run/getTotalRank` | 单次/总榜排名 |
| `RunStat/getMyTermScore` / `RunStat/getAllScore` / `RunStat/adjustTermStat` | 学期成绩（查询/全部/教师调整） |
| `Run2/allRecordList` | 全部跑步记录列表 |
| `Run/addRunComplain` | 对判定结果申诉 |
| `Run2/reportCheating` | 上报作弊（**客户端也参与判定上报**） |
| `Run2/faceVerify` / `Run2/addSchFaceInfo` / `Run2/getZfbFaceVerifyRecord` / `Run2/updateZfbStatus` | 人脸核验（自建 + 支付宝渠道） |
| `Run/getDeepknowInfo` / `Run/getGeeInfo` | 第三方风控/设备画像（getGeeInfo 疑为极验 gee、getDeepknowInfo 疑为深盾/数美类设备指纹） |
| `Run2/checkUserPassword` | 二次口令校验（改成绩/敏感操作前） |

> 注意：**本版本没有 `WpIndex` 模块**（第三方 4.3.3 复刻里提到过），
> 4.3.1 的 OSS 签名接口是 `Report/getOssSign`，不是 `Report/getOssSts`。升级时要按版本对表。

## 5. 其它业务域（简）

- 教学/课程：`StudentCourse2`、`TeacherCourse2`、`CourseStatuses2`、`CourseDocument`、`Video`(19)、`Practice`、`Plan`、`Answer`(8)、`TeachingPlan`
- 社团/社交：`StudentClub`(15)、`Club`、`Comment`、`PrivateLetter`、`Article`、`Statuses`(21)、`Discover`
- 通知/公告：`Message`(7)、`Affiche`(6)、`School`、`SchoolAdmin`(9)、`SchoolAdminList`
- 体测：`FitnessTest`(6)：任务、科目、学生名单、成绩上传
- 请假：`Vacate2`(6)
- 广告：`Zeus`(14，全部 `*_pangle` 动态加载的穿山甲广告位)、`Advertise`(4)、`AppGame`
- 设备侧：`SmartCup`(10) 蓝牙智能杯、`Robot`(11) 机器人代跑/证书
- 账号与积分：`User`(13)、`Points`、`UserPoint`、`UserRank`、`My`

功能语义的人话版见 [05-features.md](05-features.md)。