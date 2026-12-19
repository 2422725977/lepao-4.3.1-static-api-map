# 02 58MB `classes.dex` 拆解：7 个剥头 dex 体

## 现象【观察】

`classes.dex` 58,508,064 字节，0x2604 之前是壳（4 个类），之后熵在 4.9–6.1（不是加密载荷的 7.9），
能扫出 36 万条独立字符串、4,660 条中文文案、57,711 个类描述符。
⇒ **业务 DEX 的字符串池是明文的，只是每个体的 DEX 头被摘掉了。**

## 一、先定位：7 个 dex 体

剥头 DEX 的 `string_ids` 是一张**严格升序的 u4 偏移表**，用它定位体边界：

```
step 1  整文件按 u4 解读，找"连续升序、增量 < 0x40000、值落在文件内"的长 run
step 2  对每个 run 起点，在 [-0x4000, +0x8000] 内试出唯一基址 base，使 v+base 处
        能按 uleb + MUTF-8 + NUL 解出字符串（前 60 项探针）
step 3  用 4000 项抽样复验，命中率 >= 0.9 判为 string_ids，否则看 max(v) 是否很小
        （很小 ⇒ 是 type_ids），都不是 ⇒ 标记 unresolved
```

结果（[tools/locate_dex_tables.py](../tools/locate_dex_tables.py)，14 个候选）：

| # | 表偏移 | 判定 | 表项数 | 解析率 |
|---|---|---|---|---|
| 1 | `0x2a50` | **string_ids / 可解** | 59,825 | 96.3% |
| 2 | `0x3d114` | type_ids | 12,790 | — |
| 3 | `0x984700` | string_ids / **unresolved** | 64,350 | 5.4% |
| 4 | `0x9c3478` | type_ids | 10,941 | — |
| 5 | `0x1246b14` | string_ids / **unresolved** | 45,996 | 5.6% |
| 6 | `0x12739c4` | type_ids | 10,676 | — |
| 7 | `0x19ee724` | string_ids / **unresolved** | 52,186 | 6.1% |
| 8 | `0x1a2168c` | type_ids | 10,984 | — |
| 9 | `0x220cd38` | string_ids / **unresolved** | 57,340 | 5.3% |
| 10 | `0x2244d28` | type_ids | 9,699 | — |
| 11 | `0x2a4c070` | string_ids / **unresolved** | 58,462 | 4.0% |
| 12 | `0x2a851e8` | type_ids | 10,906 | — |
| 13 | `0x33e4778` | string_ids / **unresolved** | 28,506 | 7.7% |
| 14 | `0x34004e0` | type_ids | 5,224 | — |

**7 张 `string_ids` 表，表项合计 366,665**，每张紧跟一张 `type_ids`——
这就是 7 个 dex 体，且 7 个 `string_ids` 表都紧贴各自的 `type_ids`，说明**表结构完好、只是基址被打散**。

### 为什么只有第 1 个体能线性寻址【重要】

第 1 个体：`string_ids` 在 `0x2a50`，基址 `0x2650`，即表位于 `base + 0x400`；
标准 DEX 是 `base + 0x70`，多出来的 0x390 字节是壳自己塞的区域。
第 2–7 个体：表也能找到（形状、表项数、紧跟 type_ids 的关系都对），
但 `v + base` 落不到字符串上（解析率 4–8%，等同随机命中）。

做过反证：对第 2 个体取 30 个表项、在 8.9MB 的候选区间里穷举所有"合法字符串起点"，
统计 `p - v` 的直方图，**没有任何基址能同时命中多个表项** ⇒ 这些体的 `string_data`
被壳体打散/重排过，偏移表在这个构建里不可直接使用。

这不影响取数据——因为 `string_data` 本体还在，换个入口就行（见下）。

> **后续更正**：本轮进一步确认 `class_defs` 表结构本体存在（0x1A0CA0 起 884 条连续真记录），
> 但类/父类索引被壳重写成另一套空间，无法按标准语义映射 → 方法体仍不可还原。
> 详见 [07-missing-parts.md](07-missing-parts.md)。

## 二、再取串：`string_data` 结构扫描

DEX 的字符串编码是 `uleb128(utf16_len) + MUTF-8 字节 + 0x00`，
其中 **长度是 UTF-16 码元数，不是字节数**（中文一个字符 = 1 个码元、3 个字节）。

于是扫描规则：

```
遍历每个字节位置 p：
  读 p-1 起的 uleb128 L（1–2 字节）
  从 p 开始找第一个 0x00，得 raw
  要求 raw 全部 >= 0x20 且是合法 UTF-8
  校验 L == UTF-16 码元数(raw)      ← 这一步是全部关键
  通过则收录，p 跳到 NUL 之后
```

不做 UTF-16 长度校验会漏掉**所有中文串**（本样本里 4,660 条），
这是这条路最容易踩的坑，记在 [tools/extract_strings.py](../tools/extract_strings.py) 的注释里。

**结果**：

| 项 | 值 |
|---|---|
| `string_data` 扫描得到的字符串 | **366,729** |
| `string_ids` 精确解析（第 1 个体） | 57,678 |
| 合并去重后 | 262,792 |
| 7 张 `string_ids` 表项合计 | 366,665 |

扫描数（366,729）与表项数（366,665）相差 64 条——多出来的是跨体边界/表外的零星串。
**两个独立通道对上了**，这就是"7 个体都在、字符串池完整明文"的硬证据。

## 三、缺的到底是什么

- `class_defs`：用向量化条件（`class_idx < type_count`、`superclass_idx` 合法、四个 offset 落在数据区）
  扫全文件，最长"伪 class_defs" run 只有 500 条，正常应有 8,000+ ⇒ **类定义表没有以明文保留**。
- 代码段：没有 `class_defs → class_data → code_off` 这条链，`code_item` 无从索引 ⇒ **方法体不可得**。
- 第 1 个体旁证：紧随 `string_ids` 的 `type_ids`（12,790 项）里 12,511 项（97.8%）
  解析出的是真类型描述符（`L...;` / `[..` / 基本类型），说明表结构可信、只是个别串被替换。

| 能拿到 | 拿不到 |
|---|---|
| 36.6 万条字符串（接口、URL、类描述符、方法名、中文文案、JSON 字段） | 方法体字节码 |
| 类型/原型/字段/方法索引 | `class_defs`（谁属于哪个类） |
| 包结构、第三方 SDK 构成 | 签名/加密常量（VMP + native 层） |

所以本仓库交付的是**接口清单 + 功能地图 + 运行链路**，不是"反编译出来的 Java 源码"。
要拿代码只有两条路：真机让壳自己交出 dex（Frida dump `DexFile` / `InMemoryDexClassLoader`），
或者逆 `libKwProtectSDK.so` 的还原例程。两条都要真机/可跑模拟器；本轮宿主机没跑通
（Android SDK 下载被限到约 50KB/s，见 [06-evidence.md](06-evidence.md)），故无运行时证据。

## 复现

```bash
unzip -p 9463D5F0222DC2D16C33B4C96BD03A51.apk classes.dex > /tmp/classes.dex

python3 tools/locate_dex_tables.py /tmp/classes.dex -o data/dex_tables.json
python3 tools/extract_strings.py  /tmp/classes.dex --out data/

cat data/stats.json
head -5 data/endpoints.csv
```