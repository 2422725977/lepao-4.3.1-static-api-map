# 01 样本身份与壳结构

## 身份【观察】

| 项 | 值 |
|---|---|
| 文件 | `9463D5F0222DC2D16C33B4C96BD03A51.apk` |
| 大小 | 183,846,804 字节 |
| SHA-256 | `48f0b9a90e3844db2fec8e11ec7d7ee836fa5338d12917e7c85023c259a68c5b` |
| 包名 | `com.lptiyu.tanke` |
| versionName | `4.3.1`（`AndroidManifest.xml` 字符串池；业务字符串中另有 `4.3.0.299`） |
| ZIP 条目 | 6,430 个，解压后 224,303,244 字节 |
| 可读 DEX | 仅 `classes.dex`（58,508,064 字节），无 `classes2.dex` 等 |

## 壳 DEX 头部（`classes.dex` 偏移 0 处）【观察】

| 字段 | 值 |
|---|---|
| magic | `dex\n035\0` |
| file_size | 58,508,064（= 整文件大小） |
| header_size | 0x70 |
| endian_tag | 0x12345678 |
| map_off | 0x2558 |
| string_ids | size 200，off 0x70 |
| type_ids | size 43，off 0x390 |
| proto_ids | size 67，off 0x43c |
| field_ids | size 11，off 0x760 |
| method_ids | size 86，off 0x7b8 |
| class_defs | size 4，off 0xa68 |
| data | size 6,940，off 0xae8 |

`class_defs_size = 4`，对应四个类：

```
Lcom/kiwivm/security/SoLoader;
Lcom/kiwivm/security/StubApplication;
Lcom/kiwivm/security/Xkd;
Lkdp/AR;
```

`map_list` 从 0x2558 开始，共 14 项，**恰好结束于 0x2604**。也就是说壳 DEX 自身描述的数据只到 0x2604，`file_size` 字段被壳改写成了整文件大小——这是"壳 dex 在前、真实业务体 在后的拼接结构"的直接证据。

`jadx -d out --no-res` 对该 APK 只能解出这 4 个类；这是壳生效的正常表现，不代表业务代码只有 4 个类。

## assets 与 native 库【观察】

| 文件 | 大小 | 说明 |
|---|---|---|
| `assets/ijiami_1011.VData` | 124,539 | 头 `ivmp\n02`，熵 7.99，加密载荷 |
| `assets/zlsioh.dat` | 56,524 | 熵 7.99，加密载荷 |
| `lib/arm64-v8a/libijiami_1011.so` | 156,960 | 爱加密 1011 壳 |
| `lib/arm64-v8a/libKwProtectSDK.so` | 1,884,160 | 保护 SDK（导出 `JNI_OnLoad`、`init_runtime_protect`） |

`lib/` 里同时能读出 App 的技术栈，对理解功能很有用：

- `libAMapSDK_MAP_v10_1_200.so`、`libautonavi*`：高德地图/定位 → 跑步轨迹与打卡点
- `libEasyAR.so`：AR（`Run2` 里有 `getArAppointPeriodTime`、`getArAppointPlan`，学校 AR 打卡点）
- `libjl_*.so`（杰理 BLE 芯片 SDK，`libjl_fatfs`、`libjl_ota_auth` 等）：对应 `SmartCup` 模块的蓝牙智能水杯
- `libsecsdk.so`、`libdevInfo.so`、`libti-monitor.so`、`libtoolChecker.so`、`libpanglearmor.so`：设备指纹与风控/广告反作弊
- `libsqlcipher.so`、`libmmkv.so`：本地加密库
- `libgtcore.so`：极验验证码（`Login/h5_slipcode`、`Run2/checkSlipCode` 呼应）
- `libPglbizssdk_ml.so`、`libyf_ads.so`、`libkwad*`：穿山甲/亿帆等广告 SDK（对应 `Zeus` 模块动态加载 `*_pangle` 接口）

## 结论

壳把业务 DEX 整体挪到了 `classes.dex` 的 0x2604 之后，并剥掉了每个 dex 体的头部。业务代码的**字符串与索引**仍然明文保留，见 [02-unpack.md](02-unpack.md)。