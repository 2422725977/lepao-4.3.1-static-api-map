# client/ — 跑步链路调用骨架

`lepao_client.py` 是 [../docs/04-run-flow.md](../docs/04-run-flow.md) 的可执行版本：
接口路径、参数键、调用顺序、轨迹统计口径都是真的；**加密/签名与 OSS 凭据形态留 TODO**。

默认 `--dry-run`，只打印请求计划，不发起任何网络调用。

```bash
python3 client/lepao_client.py --print-stats     # 轨迹统计 + 14 个调用的计划
python3 client/lepao_client.py --gateway prod_new
```

输出（节选）：

```
{
  "distance_m": 746.7,
  "duration_s": 299.0,
  "pace_s_per_km": 400.4,
  "splits": 7
}
[dry-run] Run/stopRunV278 {"url": ".../Run/stopRunV278",
  "payload_keys": ["distance","duration","endTime","oss_key","pace","record_id","splits","sport_type","startTime"]}
```

## 三处 TODO 分别对应什么

| TODO | 位置 | 缺什么 | 怎么补 |
|---|---|---|---|
| `Envelope.encrypt` | 信封加密 | AES 的 key/iv（壳运行时才解出） | 真机 hook 加密入口，抓 key/iv 与一对明密文 |
| `Envelope.sign` | 外层签名 | 参与排序的字段集合与摘要算法 | 同一处 hook，比对不同字段改动后 sign 的变化 |
| `getOssSign` 之后 | OSS 直传 | 返回的是 policy 还是 STS、object key 规则 | 抓一次 `Report/getOssSign` 的响应 |

`LepaoClient.call` 在 `dry_run=False` 时会直接 `SystemExit`——这是故意的：
没有合法的 key/iv 与账号环境，真实发送只会得到签名错误，没有信息量。

## 统计口径的坑（已修）

距离必须用**相邻点增量**累加。早期版本用"分段起点 → 当前点"的累计距离去求和，
每个 100m 段被重复计 20 次，750m 被算成 15.2km。修完的结果：746.7m / 299s / 400.4 s/km，
7 个 100m 分段——自洽。