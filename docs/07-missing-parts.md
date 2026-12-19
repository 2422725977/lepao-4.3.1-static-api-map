# 07 没拿到的部分：VMP 载荷、class_defs 与小体积 native

本文记录"上一轮没拿到的东西"这一轮到底推进到哪、哪些被证伪、哪些被彻底排除。
结论先行：**业务 DEX 的方法体字节码无法从静态文件里按标准 DEX 语义还原**，
原因是壳重写了 `class_defs`/`method_ids` 的索引空间；能拿到的是"表片段存在"的物证和明文串/接口。
所有判断都给了可复现的字节级证据，脚本在 [tools/](../tools/)。

---

## 一、载荷长什么样【观察】

`classes.dex` 0x2604 之前是壳（4 个类：`VMPApplication`/`VMPStub` 等），之后才是业务体。

| 区域 | 偏移 | 大小 | 说明 |
|---|---|---|---|
| body1 头区 | 0x2650 | 0x51A0 | 摘头后的业务体起点（`string_ids` 在 base+0x400） |
| **VData 载荷** | 0x1A8xx0 附近 | 46,688,112B | 特殊容器，见下 |
| 尾部 | … | … | 又一段载荷 + 收尾 |

VData 容器的头部特征（十六进制）：

```
6D 70 76 69 80 45 0E 00 00 03 1D 00 ...
^ "mpvi" = "ivmp" 小端（MP 壳的 VMP 数据段标记）
```

- magic 反读为 `ivmp`；紧随 3 个 4B 长度字段：`0x000E4580`(935KB)、`0x00031D00`(204KB)、`0x00…`。
- 整段熵 ≈ **7.99**（等于随机/加密），`strings` 只能命中极短片段，
  `binwalk/xz/zlib/bzip2/lzma` 逐一试解全部失败【观察】。
- 载荷里**不含 `dex\n035\0` magic**，也不含连续 `class_defs` 结构 ⇒ 不是"再套一层 dex"。
- ⇒ **推断**：VMP 壳把业务 dex 的敏感段（很可能包含真正的 `class_defs` + 方法体 + 密钥常量）
  收进这段自有格式并加密；解密密钥只存在于运行时（壳在 `attachBaseContext` 里解，随后
  `InMemoryDexClassLoader` 加载），静态文件里没有可用材料。

## 二、native 侧为什么帮不上忙【观察】

`lib/arm64-v8a/` 下只有 6 个 .so，都不大，且都不是 VMP 主壳：

| 文件 | 体积 | 作用 |
|---|---|---|
| `libflutter.so` | 9.9MB | Flutter 引擎（页面层） |
| `libapp.so` | 6.4MB | Dart AOT 业务（**Dart 快照，静态可读串**） |
| `libhermes.so` | 7.1MB | Hermes JS 引擎（RN 页面） |
| `libreactnativejni.so` | 1.1MB | RN 桥 |
| `libsign.so` | 24KB | 签名/摘要小库，导出符号可见 `getSign` 一类 |
| `libKwProtectSDK.so` | 若干 | 快手系防护 SDK（SSL pinning/设备指纹向） |

- 没有任何 `.so` 体积够装下 VMP 解密器 + 46MB 载荷的解密逻辑；壳主体在 `classes.dex` 前 0x2604 里。
- `libsign.so` 里能读到的只有摘要/拼接逻辑，**没有** AES key、没有 RSA 私钥、没有硬编码 token。
- `libKwProtectSDK.so` 的串集中在 pinning/证书校验/设备指纹，与"解开 VData"无关。

## 三、class_defs 考古：存在，但索引空间被重写【观察 + 推断】

上一轮结论写的是"`class_defs` 被摘掉"。这一轮把它推翻了一半，又证明它仍然不可用。

### 3.1 表结构本体是好的

body1 的 id 表可以线性寻址（基址 0x2650）：

| 表 | 偏移 | 项数 | 是否可用 |
|---|---|---|---|
| `string_ids` | 0x2A50 | 59,825 | 可用（96.3% 解析率） |
| `type_ids` | 0x3D114 | 12,790 | 可用（**值是 string_ids 下标，需两层跳转**） |
| `proto_ids` | 0x4729C 起 | 14,421 | 疑似（尾部串到 field 区） |
| `field_ids` | 未定 | — | 未定位 |
| `method_ids` | 0x23D5 起算 | 43,366 条可抢救 | 分片，见 3.3 |
| `class_defs` | 0x1A0CA0 起 | **884 条连续真记录** | 结构真、索引空间错，见 3.2 |

884 条片段的判据：32B/条，字段序为
`class_idx / access_flags / superclass_idx / interfaces_off / source_file_idx / annotations_off / class_data_off / static_values_off`，
`class_idx` 严格升序且唯一（0x15C8..0x19BC），每条 `class_data_off` 指回的
`uleb(static_fields)(instance_fields)(direct_methods)(virtual_methods)` **884/884 全部自洽**。

导出物证：[data/class_defs_fragment_884.json](../data/class_defs_fragment_884.json)
（每条含 `pos / class_idx / desc / acc / f2 / class_data_off / counts`）。

### 3.2 但把它扩展到全量就是误报

| 检验 | 期望 | 实测 |
|---|---|---|
| `L...SportTaskStudentSearchActivity;` 的 class_def | 存在且方法数几十 | 全文件只有 1 条 `class_idx=0x474` 且自洽的记录（@0x18A820），counts `(0,0,1,0)`、`super=0x23F`(`Lbutterknife/Unbinder;`) ⇒ 不是真类 |
| databinding 类的父类 | `Landroidx/databinding/ViewDataBinding;` = type idx **0x182** | 记录的 `super` 字段恒为 **0x2CD9**（6,487 次） |
| `field2`（我们当 super 用）全文件高频值 | 应该是若干真实父类 | `0x1`(14,978) / `0x0`(14,935) / `0x595E`(10,663) / `0x6` / `0x2CD9` / `0x2` |

`0x2CD9` = 11,481 在 body1 的 type_ids 里是 `Ljavax/microedition/khronos/egl/EGL10;`，
而 databinding 类绝不可能继承 EGL10 ⇒ **`class_defs` 里的类/父类索引不是 body1 的 `type_ids` 索引空间**，
壳在打包时把它重写成了一套全包合并的索引（很可能就是上一轮统计到的 57,711 个类描述符那张全局表）。

**推断**：壳做了 `class_idx -> 全局 type 表` 的重映射，而 `class_data_off` 仍指向 body1 的
数据段。两个索引空间混在同一张表里，导致"类名能解析、但解析出来的是别的类"，
方法体也就无法可靠归属到类。

### 3.3 method_ids 是分片存活的

从种子 0x121E48 正/反向抢救，得 43,366 条合法 `method_id`（class_idx 单调、proto/name 索引自洽），
垃圾间隔大小分布 `8B×738 / 16B×172 / 24B×99 / 32B×85 …`，**非周期**（说明有条目被替换或抹除）。
用"类的方法块长度 == class_data 方法数"投票校准，787 票落在起始索引 23,707（0x5C9B），
次高 119 票 0x5C9A ⇒ 表起始索引 = **9,173（0x23D5）**，覆盖 method idx 9,173..52,538。

### 3.4 重建 dex 试过，产物不可信

[`tools/recover_body1.py`](../tools/recover_body1.py) 走完了全流程：严格扫 `class_defs`（10,285 类 / 105,189 方法）、
抢救 `method_ids`、投票校准、按 Dalvik 格式表解码指令、输出 smali。
另有一个一次性重建脚本（写 0x70 字节标准头、magic `dex\n035` 正确、末尾追加 class_defs 连续区、补 map_list、sha1+adler32），
产出 10,325,408B 的 `/tmp/body1.dex`；该脚本验证失败后未入库。

**但两类产物都被判定为不可用并已删除**：

- 重建 dex 含 11,140 个误报类，最后一个类描述符是 `a050dc`（乱码）⇒ 索引空间错位没修好，jadx 无法作为可信输入。
- smali 里出现 `Lbutterknife/Unbinder;` 当父类、`source_file_idx` 解析成 `THREAD_POOL_EXECUTOR` 之类
  ⇒ 方法体挂错类，读它等于读假代码。

仓库只保留"表片段存在"的物证，不保留任何无法验证的反编译产物——**宁缺勿假**。

## 四、还没拿到的东西（明确清单）

| 目标 | 状态 | 静态路线的唯一出路 |
|---|---|---|
| AES key / iv | 未拿到 | VData 解密（运行时）或壳内存 dump |
| `sign` 参与字段与拼接顺序 | 部分（`libsign.so` 有摘要逻辑） | Frida hook `getSign` 入参 |
| `Run/stopRunV278` 真实响应体 | 未拿到（只有接口名与参数线索） | 抓包或运行时 hook |
| `Report/getOssSign` 返回结构 | 未拿到 | 同上 |
| 方法体级代码（smali/伪代码） | 不可用 | 运行时 dump 解密后的 dex |

## 五、下一步该怎么做（动态路线）

1. 设备/模拟器装 4.3.1，`frida -U -f com.lptiyu.tanke`，在 `attachBaseContext` 之后
   hook `dalvik.system.InMemoryDexClassLoader.<init>`，把传进去的 `ByteBuffer` 落盘 ⇒ 直接拿到解密后的业务 dex。
2. 同样 hook `libsign.so!getSign`（或 Java 层签名工具类），记录 `(path, params, timestamp)` 与返回值 ⇒ 签名算法与 key。
3. 抓 `Run2/beforeRunV260` → OSS PUT → `Run/stopRunV278` 全链路，补全响应结构。

静态侧到此为止：明文串、57,711 个类名、接口清单、参数线索、跑步链路都已在本仓库；
再往下必须进运行时。