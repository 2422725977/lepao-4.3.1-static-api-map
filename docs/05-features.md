# 05 功能地图（按业务域）

三个证据层级：
- **接口**：`string_ids` 表里的 `Module/action`（【观察】）
- **文案**：`classes.dex` 明文中文串（【观察】，见 [data/zh_strings.json](../data/zh_strings.json)）
- **类**：57,828 个类描述符里的包路径（【观察】），能定位到界面层归属

---

## 1. 乐跑（核心，34 接口）

跑步、打卡、成绩、申诉的完整链路见 [04-run-flow.md](04-run-flow.md)。域内功能点：

| 功能 | 接口 | 文案证据 |
|---|---|---|
| 开跑 | `Run2/beforeRunV260` | `乐跑规则`、`乐跑须知` |
| 打卡 | `Signin/signin`、`Signin/getSinginListV278`、`Signin/setRunArea` | `不在范围不能打卡`、`不在签到范围内`、`不在时间不能打卡`、`不在签到时间`、`二维码签到`、`成功打卡的点 loggedRegions`、`之前打卡` |
| 打卡点分配 | `Run2/getStudentVenaPoint`、`Run2/getVenaPointInfo`、`Run/setRunZone` | `一公里内的点足够直接返回`、`一公里的过多 随机取count个`、`一公里的过少 剩下的点从2公里取`、`数据库里面存的数目不一样，则重新分配打卡点` |
| 结束/判定 | `Run/stopRunV278`、`Run/recordDetailV270` | `一票否决`、`个点，现在结束成绩无效，确定要结束吗？` |
| 抓拍 | `Run2/getCaptureStatus` | `已抓拍`、`抓拍详情`、`暂无抓拍记录`、`还需抓拍` |
| 人脸 | `Run2/faceVerify`、`Run2/addSchFaceInfo`、`Run2/getZfbFaceVerifyRecord` | `人脸注册`、`人脸识别打卡成功`、`人脸验证失败，是否继续跑步，如果继续跑步，成绩可能无效` |
| 成绩 | `Run/runScore`、`RunStat/getMyTermScore`、`RunStat/getAllScore`、`RunStat/adjustTermStat` | `乐跑成绩` |
| 排行 | `Run/getRank`、`Run/getTotalRank`、`UserRank/rankList` | `乐跑榜` |
| 预约 | `Rule/newRunning`、`RunningData/*`、`Running/applyFreeRun` | `乐跑预约` |
| 申诉 | `Run/addRunComplain` | `在线申诉`、`申诉提交成功`、`请选择或填写申诉原因`、`为空，无法进入申诉` |
| 配速 | 本地统计后随 `stopRun` 提交 | `分段100m配速 s` |

**产品层面的三个坑（从文案读出来的）**

1. 打卡点选择是**服务端按距离分层**给的（1km 内够用就直接给，过多随机取，过少从 2km 补），
   客户端本地生成的"打卡点"必然与服务端不一致 ⇒ 被判无效。
2. 结束跑步时如果打卡点不够，App 会弹"成绩无效，确定要结束吗？"——说明**无效判定在结束前就能预判**。
3. `一票否决` 出现在成绩语境里 ⇒ 存在单一条件直接判无效（最可能是设备指纹或人脸）。

---

## 2. 课堂/考勤（签到）

| 模块 | 接口 | 说明 |
|---|---|---|
| `Signin` | `getSigninLog`、`getSinginListV278`、`setRunArea`、`signin` | 学生签到 |
| `StudentSignin2` | 2 个 | 学生签到二代接口 |
| `TeacherSignin` / `TeacherSignin2` | 3 + 9 | 教师发签到、查签到、补签 |
| `My/getSignupPoints` | — | 我的签到积分 |

文案：`二维码签到`、`不在签到范围内`。类包：`activities/watch`（85 个类，手表端签到？）。

---

## 3. 体测

`FitnessTest`（6）：`getTask`、`getTaskDetail`、`subjectList`、`getStudentList`、`uploadResult`、`getResultList`。

文案：`体测二维码`、`体测成绩`、`人体传感器`、`会帮你关闭 体适能的 支付保护（文案后期定）`。
⇒ 学校体测任务下发 → 学生按科目录入/采集 → 上传 → 教师看结果。`体适能` 是另一款 App，这里只出现在文案里（跳转提示）。

---

## 4. 请假 / 免测

`Vacate2`（6 个接口，含审批）。文案：`人免测`（体测免测申请），请假本身的中文串在资源表里（dex 内未见"请假"二字）。

---

## 5. 课程与在线学习

| 模块 | 接口数 | 功能 |
|---|---|---|
| `StudentCourse2` / `StudentCourse` | 5 / 7 | 我的课程、课程详情、选课 |
| `TeacherCourse2` | 12 | 教师课程管理 |
| `CourseStatuses2` | 11 | 课程动态（发帖/评论/置顶/删除/消息） |
| `CourseDocument` | 2 | 课程资料（分类 + 文档列表） |
| `Video` | 19 | 视频学习：进度、打卡、下载、播放 |
| `Practice` / `Plan` / `Answer` | 4 / 2 / 8 | 练习、考试计划、答题与成绩单 |
| `TeachingPlan` | 3 | 教学计划 |

文案：`今天本视频已打卡`、`你有正在学习的视频任务，是否恢复？`、`在线考试`、`考试已结束`、`离开考试`、`考试分值：`、`上课时间：`、`上课地点：`。
**视频学习有独立打卡**（不是跑步打卡），走 `Video` 模块。

---

## 6. 社团 / 社交 / 内容

`StudentClub`(15)、`Club`(6)、`Article`(9)、`Comment`(4)、`Statuses`(21)、`Discover`(4)、`PrivateLetter`(3)、`Affiche`(6)、`Message`(7)、`School`(8)、`SchoolAdmin`(9)。

文案：`政府机构及社会团体`（这条其实是广告 SDK 的分类串，不是社团功能——**说明中文文案池混入了三方 SDK 的串，做语义时要注意来源**）。

---

## 7. 智能水杯 `SmartCup`（10）— 值得单独说

```
queryNearbyCup / queryOpenCupPwd / openCupById / sendOpenCupPwd / setOpenCupPwd
stopUseCup / refreshCupState / cupUseRecord / checkLepaoPwd / getTips
```

配合 native `libjl_{auth,crc,fatfs,ota_auth,pack_format}.so`（杰理 BLE 芯片 SDK）⇒
**这是一个蓝牙智能水杯**：靠近查询 → 取/设开盖密码 → 开盖 → 使用记录 → 状态刷新 → 停止使用。
`checkLepaoPwd` 说明开盖口令与"乐跑"账号绑定（可能是运动补水打卡联动）。

接口名是【观察】，"蓝牙水杯"是【推断】：证据是杰理 SDK + `sendOpenCupPwd/setOpenCupPwd/openCupById` 这套语义 +
`queryNearbyCup`（附近设备扫描）。dex 内**没有**中文文案支持（UI 文案在资源表），所以这条结论的置信度低于跑步链路。

---

## 8. 机器人代跑 / 运动证书 `Robot`（11）

```
appointRobotSports / cancelAppointRobot / studentRobotAppointList / robotAppointDetail
robotProcessList / robotSportsReport / generateSportsCert / getSportsCertList / checkTermCert
getArAppointPlan / getArAppointPeriodTime
```

【推断】这是**官方提供的"代跑"服务**：预约 → 机器人执行 → 出具运动报告 → 生成证书 → 学期证书校验。
与 AR 结合（`getArAppointPlan`、`getArAppointPeriodTime` + `libEasyAR.so`）⇒ 在指定时段去 AR 点位完成动作。
`checkTermCert` 与 `RunStat` 并列，说明证书可用于替代/佐证学期成绩。

这一条对本次任务的直接含义：**如果目标是让跑步数据被认可，走 `Robot`/`AR` 预约通道是产品自身提供的能力**，
不需要伪造轨迹——但需要满足预约条件（学期、时段、点位）。仅作技术说明，未做任何调用。

---

## 9. 广告与商业化（`Zeus` 14 + `Advertise` 4 + `AppGame` 1）

> `Zeus/*_pangle` 这 14 条是从 dex 串里命中但**不属于乐跑业务接口**的第三方 SDK 类路径，
> 已剔除出 332 条业务清单，此处仅作技术栈说明。

`Zeus` 下的名字全部带 `_pangle` 后缀（穿山甲），且是**动态下发**的广告位配置（`Zeus/getXxxConfig_pangle` 形态）。
native：`libPglbizssdk_ml.so`、`libpanglearmor.so`、`libyf_ads.so`。类包：`com/byazt`(8,547)、`com/yfanads`(4,655)、`com/beizi`(1,302)、`com/kwad`(496)。
⇒ 广告是这套 App 的主要变现，与功能无关，但**它是"功能地图里类数最多的一块"**，做去广告/瘦身时优先动这里。

---

## 10. 账号 / 积分 / 消息 / 其它

| 模块 | 数 | 功能 |
|---|---|---|
| `Login` | 5 | 快捷登录、验证码、极验、学生认证、跳转检查 |
| `User` / `UserAccount` | 13 / 6 | 资料、绑定、换绑 |
| `Points` / `UserPoint` / `UserRank` | 1 / 2 / 1 | 积分规则、积分榜、总榜 |
| `Message` | 7 | 系统/学校/评论/点赞消息、未读数 |
| `Index` / `Home` / `More` / `General` / `Faq` / `Question` | 各 1–2 | 首页、Banner、FAQ、反馈、分享图 |
| `Game` | 6 | 小游戏、游戏榜、奖金、口令 |
| `Appoint` | 6 | 场馆/健身课预约（`getSchoolFitClass*`、`setOnAppointment`） |
| `System` / `Discover` | 2 / 4 | 系统配置、发现页 |

---

## 11. 类结构对应的界面层（抽样）

| 包 | 类数 | 对应 |
|---|---|---|
| `activities/school_run` | 116 | 乐跑（跑步主界面、记录、排行） |
| `activities/schoolrunrank` | 77 | 乐跑榜 |
| `fragments/schoolrundetail` | 73 | 跑步详情 |
| `activities/watch` | 85 | 手表端（Wear） |
| `activities/onlinecourse` | 56 | 在线课程 |
| `activities/video/main` | 47 | 视频学习 |
| `activities/unittest` | 45 | 体测 |
| `activities/onlineexam` | 43 | 在线考试 |
| `activities/school_notification` | 46 | 学校通知 |
| `activities/circledetail` | 80 | 圈子（社交） |

（全量 57,828 个描述符见 [data/class_descriptors.json](../data/class_descriptors.json)。）