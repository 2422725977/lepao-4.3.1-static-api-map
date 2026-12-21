# 步道乐跑 Android 4.3.1 静态接口与功能地图

对 `com.lptiyu.tanke`（步道乐跑 4.3.1）做静态逆向的产物仓库：**从壳化 APK 里把业务接口清单、跑步链路、功能模块地图挖出来**，并记录壳结构与"为什么拿不到 Java 代码"的取证过程。

- 样本：`9463D5F0222DC2D16C33B4C96BD03A51.apk`，183,846,804 字节
- SHA-256：`48f0b9a90e3844db2fec8e11ec7d7ee836fa5338d12917e7c85023c259a68c5b`
- 包名：`com.lptiyu.tanke`；manifest 中 `versionName = 4.3.1`，字符串里另有 `4.3.0.299`
- 壳：爱加密系（`com.kiwivm.security.*`，`assets/ijiami_1011.VData` 以 `ivmp` 开头，`libKwProtectSDK.so`）
- 本仓库全部结论来自**对 APK 自身字节的静态分析**，没有执行 APK、没有联网调用线上接口、没有提交任何跑步数据。

## 一句话结论

`classes.dex` 有 58,508,064 字节，但开头是一个只有 4 个类的壳 DEX；壳之后是被剥掉 DEX 头的 **7 个 dex 体融合体**（`string_ids` 表项合计 366,665）。字符串、类型、类描述符全部明文可读（`string_data` 结构扫描取回 366,729 条，与表项数吻合），`class_defs` 与代码段没有以可解析形式保留，所以：

- **能拿到**：332 个业务接口（60 个模块，另有 14 条第三方 SDK 伪命中已剔除）、57,711 个类描述符、305 个 URL、4,660 条中文文案、参数字段名证据
- **拿不到**：方法体 / 签名算法实现 / 加密常量（这部分在壳的 VMP 与 native 层）

跑步主链路已可执行：加密/签名/请求头 + 轨迹生成 + OSS 直传 + `stopRun` 业务体全部到位，见 [docs/09-protocol-port.md](docs/09-protocol-port.md) 与 [docs/10-run-pipeline.md](docs/10-run-pipeline.md)。
业务 DEX 的方法体字节码拿不到（壳重写了 `class_defs` 索引空间），原因见 [docs/07-missing-parts.md](docs/07-missing-parts.md)；
可静态拿到的全部在这：明文串、57,711 个类名、332 个接口、参数线索、跑步链路。

这条链的每一步都有可复现的脚本，见 [docs/02-unpack.md](docs/02-unpack.md) 与 [tools/](tools/)。

## 目录

| 路径 | 内容 |
|---|---|
| [docs/01-sample.md](docs/01-sample.md) | 样本身份、壳 DEX 结构、assets 与 native 库 |
| [docs/02-unpack.md](docs/02-unpack.md) | 58MB dex 拆解：7 个融合 dex 体、表定位算法、缺什么 |
| [docs/03-api-map.md](docs/03-api-map.md) | 332 个业务接口、60 个模块、路由与网关 |
| [docs/04-run-flow.md](docs/04-run-flow.md) | 跑步链路详解：开始跑→时间戳→OSS→结束→成绩→反作弊 |
| [docs/05-features.md](docs/05-features.md) | 功能地图：体测、签到、请假、课程、智能杯、机器人代跑等 |
| [docs/06-evidence.md](docs/06-evidence.md) | 证据分级、已核实/未核实、复现命令 |
| [docs/07-missing-parts.md](docs/07-missing-parts.md) | **没拿到的部分**：VMP 载荷、class_defs 索引空间被重写、smali 为何不可信 |
| [docs/08-wx-alignment.md](docs/08-wx-alignment.md) | **小程序侧取签名**：wxapkg 解包、sign 扫描、与 4.3.1 对齐表 |
| [docs/09-protocol-port.md](docs/09-protocol-port.md) | **协议落地**：AES/SignMD5/真机指纹头已移植 |
| [docs/17-open-app-troubleshoot.md](docs/17-open-app-troubleshoot.md) | **点不开怎么办**：加固包命中 `UniverseSecNo2` 自杀；隐藏 root / 换干净机 / Frida / 扫码 |
| [docs/16-store-build-433.md](docs/16-store-build-433.md) | 商店版 4.3.3 也是加固包，root 机上启动即自杀；MMKV 里目前无 token |
| [docs/15-vmp-shell-runtime.md](docs/15-vmp-shell-runtime.md) | 4.3.1 包是 VMP 壳包，真机启动即 `signal 9` 自杀（实测证据） |
| [docs/14-thirdparty-login.md](docs/14-thirdparty-login.md) | 为什么只有 QQ/微信登录 + 从 MMKV/Frida 取 token 的三条路 |
| [docs/13-login-alternatives.md](docs/13-login-alternatives.md) | 7 条登录路对比（扫码/refresh/短信码/第三方），含 `login_alt.py` |
| [docs/12-multi-school.md](docs/12-multi-school.md) | **多校适配**：学校档案 `schools.json` + `discover_school.py` 用账号现场认领 school_id |
| [docs/11-login-channel.md](docs/11-login-channel.md) | **登录通道实测**：主 API 在 `api3`，H5 学号+密码+验证码可用，v3 `loginByPwd` 存在待参数 |
| [docs/10-run-pipeline.md](docs/10-run-pipeline.md) | **一次完整跑**：双引擎轨迹 + log_data/step_info + OSS 直传 + stopRun 业务体，`--once` 真发 |
| [data/endpoints.csv](data/endpoints.csv) | 全量接口 CSV（module,action,path,source,third_party） |
| [data/modules_table.md](data/modules_table.md) | 按模块分组的完整接口表 |
| [data/endpoints_by_module.json](data/endpoints_by_module.json) | 同上，JSON |
| [data/zh_strings.json](data/zh_strings.json) | 4,660 条中文文案（功能语义证据） |
| [data/urls.json](data/urls.json) | 305 个 URL，含业务网关与 OSS |
| [data/class_descriptors.json](data/class_descriptors.json) | 57,711 个类描述符 |
| [data/param_key_evidence.json](data/param_key_evidence.json) | 参数字段名在字符串表中的出现次数 |
| [data/dex_tables.json](data/dex_tables.json) | 14 个候选表的分类（7 张 string_ids + 7 张 type_ids） |
| [data/stats.json](data/stats.json) | 上面所有数字的机器可读版本 |
| [data/non_business_matches.json](data/non_business_matches.json) | 14 条穿山甲 SDK 类路径伪命中（剔除依据） |
| [tools/locate_dex_tables.py](tools/locate_dex_tables.py) | 从任意剥头融合 dex 里定位字符串表 |
| [tools/extract_strings.py](tools/extract_strings.py) | 导出字符串/接口/URL/中文文案 |
| [client/lepao_client.py](client/lepao_client.py) | 跑步链路调用骨架（占位符版，未接线上环境） |

## 关键数字

| 项 | 值 | 来源 |
|---|---|---|
| 壳 DEX 类数 | 4 | 壳 map_list（0x2558）与 class_defs_size |
| 壳 DEX 结束偏移 | `0x2604` | map_list 逐项推导 |
| 融合 dex 体数量 | 7（表项合计 366,665） | 全文件升序 u4 表扫描 |
| 字符串索引总数 | 366,665 | 7 张表 size 之和 |
| 业务接口 | 332（60 模块） | 全串精确匹配 `^Module/action(V\d{2,3})?$` |
| 字符串（去重） | 262,792 | `string_ids` 精确解析 + `string_data` 结构扫描 |
| 类描述符 | 57,711 | 同上，`L...;` |
| 业务 URL | 32（总 URL 305） | 同上，`http(s)://` |

## 跑步链路（本仓库重点）

```
Run2/beforeRunV260     开始跑步（拿到本次跑步的会话/额度）
Run/getTimestampV278   取服务器时间（客户端时间不可信）
Report/getOssSign      取 OSS 直传签名
  → OSS PUT            轨迹文件直传阿里云 OSS
Run/stopRunV278        结束跑步（提交轨迹引用 + 概要）
Run/recordDetailV270   拉本次记录详情/复核结果
Run2/gyroscope         陀螺仪数据补传
RunStat/getMyTermScore 本学期成绩
```

抗作弊/风控相关（同版本内）：`Run2/checkUserDeviceV278`、`Run2/simVerify`、`Run2/getDeviceCheckInfo`、
`Run2/reportCheating`、`Run2/faceVerify`、`Run2/getCaptureStatus`、`Run/setRunZone`、`Run2/getVenaPointInfo`。
细节与推断依据见 [docs/04-run-flow.md](docs/04-run-flow.md)。

## 证据约定

- 【观察】= 直接从样本字节读出，可复现
- 【推断】= 由命名、上下文、同类接口推导，未执行验证
- 【外部参考】= 来自公开的第三方实现/文档，**不是**本样本的实测结论

本仓库不含密钥、不含 token、不含任何可用账号凭据；`client/` 里的都是占位符。