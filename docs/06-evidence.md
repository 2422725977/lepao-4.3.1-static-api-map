# 06 证据分级与复现

## A. 已核实（直接从样本字节读出，可复现）

| # | 结论 | 证据位置 | 复现 |
|---|---|---|---|
| A1 | 包名 `com.lptiyu.tanke`，versionName `4.3.1` | `AndroidManifest.xml` 字符串池 | `unzip -p $APK AndroidManifest.xml \| strings -el \| grep 4.3` |
| A2 | 文件 183,846,804 B，SHA-256 `48f0b9a90e3844db2fec8e11ec7d7ee836fa5338d12917e7c85023c259a68c5b` | 文件本身 | `shasum -a 256 $APK` |
| A3 | 壳为爱加密系，`classes.dex` 只有 4 个类 | dex 头 `class_defs_size=4`、map_list 结束于 0x2604 | `python3 tools/locate_dex_tables.py` 前的头部 dump |
| A4 | 壳之后拼接 7 个剥头 dex 体，`string_ids` 表项合计 366,665 | 14 个候选表分类（7 string_ids + 7 type_ids） | `python3 tools/locate_dex_tables.py /tmp/classes.dex` |
| A5 | 7 个 dex 体的 `string_data` 是明文，共取到 366,729 条字符串 | 结构扫描（uleb UTF-16 长度 + MUTF-8 + NUL） | `python3 tools/extract_strings.py /tmp/classes.dex --out data/`；看 `data/stats.json` |
| A6 | 存在 332 个业务接口 / 60 个模块 | 全串精确匹配 `^Module/action(V\d{2,3})?$` | `wc -l data/endpoints_business.json` |
| A7 | 业务网关 `api2.lptiyu.com/v3/api.php`、`api.lptiyu.com/v3/index.php`、`goapi.runmefit.cn/api` 等 32 条 | `data/urls.json` | `python3 -c "import json;print([u for u in json.load(open('data/urls.json')) if 'lptiyu' in u or 'runmefit' in u])"` |
| A8 | `Report/getOssSign` 是本版本 OSS 凭据接口（非 `getOssSts`） | `data/endpoints.csv` | `grep -i oss data/endpoints.csv` |
| A9 | 跑步面 34 个接口及其名字（`beforeRunV260`、`getTimestampV278`、`stopRunV278`、`recordDetailV270`…） | 同上 | `grep -E "^(Run|Run2|Report|RunStat)/" data/endpoints.csv` |
| A10 | 反作弊面存在：设备、SIM、陀螺仪、抓拍、人脸、极验、第三方画像、客户端举报 | 接口名 + `data/zh_strings.json` 文案 | `grep -c "" data/zh_strings.json`；搜"人脸/抓拍/一票否决" |
| A11 | 打卡点由服务端分层下发（1km 内够用直给、过多随机、过少从 2km 补） | 文案串：`一公里内的点足够直接返回`、`一公里的过多 随机取count个`、`一公里的过少 剩下的点从2公里取` | `grep 一公里 data/zh_strings.json` |
| A12 | 成绩存在"一票否决"与结束前预判 | 文案：`一票否决`、`个点，现在结束成绩无效，确定要结束吗？` | `grep 一票否决 data/zh_strings.json` |
| A13 | 智能水杯是 BLE 设备（杰理芯片 SDK） | `libjl_{auth,crc,fatfs,ota_auth,pack_format}.so` + `SmartCup` 10 个接口 | `unzip -l $APK \| grep libjl` |
| A14 | 广告是主要变现，且介入设备指纹 | `Zeus` 伪命中 14 条、`Advertise` 4 条、`libpanglearmor.so`、`libyf_ads.so` | `unzip -l $APK \| grep -E "pangle\|yf_ads"` |
| A15 | 类层面：`activities/school_run`(116)、`schoolrunrank`(77)、`fragments/schoolrundetail`(73) 等 | `data/class_descriptors.json` | `grep -c school_run data/class_descriptors.json` |

## B. 未核实（推断或有外部依据，**不要**当成实测结论）

| # | 说法 | 依据 | 确认方式 |
|---|---|---|---|
| B1 | 请求体是 AES-128-CBC + PKCS7 + Base64，外层 MD5 排序签名，`ostype=5` 代表 Android | 字符串表里 `ostype`/`data`/`sign`/`md5`/`iv` 并存；算法细节来自**第三方对同款 App 的复刻**，不在本样本可读字节内 | 真机 hook 加密入口，抓 key/iv 与明密文对 |
| B2 | `Run2/beforeRunV260` 下发"规则 + 打卡点 + run 句柄" | 与 `stopRunV278` 成对、版本号最低、文案支持 | 真机抓一次开跑的请求/响应 |
| B3 | OSS 是 policy/STS 直传，key 交给 `stopRun` | `oss-cn-hangzhou.aliyuncs.com` + `getOssSign` 语义 | 同上，看 `getOssSign` 响应结构 |
| B4 | `Run/recordDetailV270` 返回 `is_valid` 与原因码 | 参数键 `is_valid`(2 处) + 文案"成绩无效" | 抓一次被判定无效的记录 |
| B5 | `SmartCup` 是"靠近→取/设开盖密码→开盖→使用记录"的蓝牙水杯 | 接口名 + 杰理 SDK；**dex 内无中文文案支持** | 真机扫一次 BLE 广播 + 走一次 `queryNearbyCup` |
| B6 | `Robot` 是官方代跑/运动证书服务 | 接口名（`appointRobotSports`、`generateSportsCert`、`checkTermCert`）+ AR 相关接口 | 抓 `robotProcessList` 响应 |
| B7 | `getGeeInfo`/`getDeepknowInfo` 是极验/设备画像 | 命名 + `libgtcore.so` | 抓请求体 |
| B8 | `Vena` = 打卡网点（不是"静脉"） | 命名 + 与 `Signin`/`setRunZone` 的语义关系 | 抓 `getStudentVenaPoint` 响应 |

## C. 本轮环境限制（为什么没有运行时证据）

| 尝试 | 结果 |
|---|---|
| `jadx -d out --no-res $APK` | 只解出壳的 4 个类（预期行为，壳生效） |
| `brew install --cask android-commandlinetools` | 报 exit 0 但实际未落盘，`sdkmanager: command not found` |
| 直下 `commandlinetools-mac-*.zip`（153MB） | 600 秒只到 34.5MB（≈50KB/s），超时 |
| `adb` / AVD | 宿主机无，无法起模拟器，因此**无法**用 Frida dump dex 或 hook 加密 |

⇒ 本仓库的定位因此明确：**静态可得的部分做到极限（字符串、接口、链路、功能地图），
运行时才有的部分（算法常量、响应结构、判定细节）标为 B 类未核实，不编造。**

## D. 数据可信度分层

`data/endpoints.csv` 里 `source` 字段：

- `ids` — 第 1 个 dex 体的 `string_ids` 精确解析，最可信
- `data` — `string_data` 结构扫描，正文可信（有 UTF-16 长度校验），但理论上存在跨串拼接风险

`third_party=1` 的 14 条已从业务清单剔除，见 `data/non_business_matches.json`：
它们是真串（文件里以 `\x10Zeus/init_pangle\x00` 这种标准编码存在），
但属于穿山甲 SDK 的动态加载组件路径，不是服务端 action。

## E. 一键自检

```bash
cd lepao-4.3.1-static-api-map
python3 tools/locate_dex_tables.py /tmp/classes.dex     # 期望: 14 候选 / 1 可解 / 7 type_ids
python3 tools/extract_strings.py  /tmp/classes.dex --out /tmp/chk
python3 - <<'PY'
import json
s=json.load(open('/tmp/chk/stats.json'))
assert s['string_ids_tables']==1
assert s['unresolved_entries']+s['string_ids_entries']==366665
assert s['endpoints_business']==332 and s['modules_business']==60
assert s['endpoints_third_party']==14
print('OK', s)
PY
```

任何一条对不上，说明样本不是 `48f0b9a90e3844db2fec8e11ec7d7ee836fa5338d12917e7c85023c259a68c5b`。