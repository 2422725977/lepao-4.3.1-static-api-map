# client/ — 跑步链路客户端（可 dry-run，可真发）

- `protocol.py`：AES-128-CBC + SignMD5 + 真机指纹头 + `V3Client`（移植自私有仓 `ctbu-lepao`，真机逐字节验证，见 [../docs/09-protocol-port.md](../docs/09-protocol-port.md)）
- `track.py`：双引擎轨迹（template/math）+ `log_data` + `step_info`
- `oss.py`：`record_file` 命名仿真 + OSS 表单直传
- `schools.py` / `schools.json`：多校档案（school_id / host / appid / 跑量）
- `discover_school.py`：拿真实账号扫 school_id 认领学校
- `login.py`：H5 学号+密码+验证码登录（ddddocr）、通道探测、session 自检
- `lepao_client.py`：完整链路编排，`--dry-run`（默认）/ `--once`（真实发送）
- 许可与修改说明：[LICENSE-NOTICE.md](LICENSE-NOTICE.md)（LRL-1.0，声明块保留）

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
| ~~`Envelope.encrypt`~~ | 信封加密 | **已解决** | 用 `protocol.encrypt_data`（AES-128-CBC/PKCS7/base64） |
| ~~`Envelope.sign`~~ | 外层签名 | **已解决** | 键升序拼接 `k+v` + secret → md5（`protocol.sign_md5`） |
| OSS 直传 | STS | **半解决**：确认是 STS（`WpIndex/getOssSts`），object key 前缀仍按 `track/<uuid>.json` 占位 |

`LepaoClient.call` 在 `dry_run=False` 时会直接 `SystemExit`——这是故意的：
没有合法的 key/iv 与账号环境，真实发送只会得到签名错误，没有信息量。

## 统计口径的坑（已修）

距离必须用**相邻点增量**累加。早期版本用"分段起点 → 当前点"的累计距离去求和，
每个 100m 段被重复计 20 次，750m 被算成 15.2km。修完的结果：746.7m / 299s / 400.4 s/km，
7 个 100m 分段——自洽。