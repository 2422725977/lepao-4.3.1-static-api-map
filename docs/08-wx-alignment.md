# 08 小程序侧取签名：路线、工具与对齐表

结论：**小程序的 `sign`/`encrypt`/OSS 逻辑是明文 JS，不需要真机 hook。**
本文给出解包 → 扫描 → 复刻 → 与 4.3.1 对齐的完整流程，工具已入库并自测通过。

---

## 一、为什么走小程序侧

| | 小程序 | 4.3.1 APK |
|---|---|---|
| 代码形态 | `wxapkg` 解包即得可读 JS | VMP 加密载荷（`ivmp`），`class_defs` 索引空间被重写 |
| 签名实现 | 请求拦截器里一行 `header.sign = md5(...)` | 运行时才解出，静态无 key |
| 改一行验证 | 立刻生效 | 要重打包重签 |

两者一般打同一后端（`api.lptiyu.com` / `api2.lptiyu.com` / `prod_new` 网关），
算法同源概率高，剩余差异集中在 `app_version` / `ostype` / 时间戳单位这类头字段，
这些在 [docs/03-api-map.md](03-api-map.md) 与 [data/param_key_evidence.json](../data/param_key_evidence.json) 里已有。

## 二、工具（均已自测）

| 工具 | 作用 | 自测 |
|---|---|---|
| [tools/wxapkg_unpack.py](../tools/wxapkg_unpack.py) | 纯 Python 解 wxapkg：v1 明文 + PC 端 AES-128-CBC（`key = md5(wxid)`）；支持主包/分包目录批量 | 构造 3 文件包（185B）→ 解出 3/3，内容比对一致 |
| [tools/wx_sign_scan.py](../tools/wx_sign_scan.py) | 扫 JS 里的 `sign=` / `md5(` / `AES(` / key 字面量 / 时间戳 / 接口路径，产出 `data/wx_sign_spec.json` | 命中夹具里的 `md5(p)` 调用 |

## 三、执行流程

```bash
# 1. 解包（--wxid 只在 PC 加密包需要；文件名形如 wx<id>_<ver>.wxapkg 会自动推断）
python3 tools/wxapkg_unpack.py /path/to/wxapkg_dir -o /tmp/wx
python3 tools/wxapkg_unpack.py /path/to/x.wxapkg --list        # 只看文件表

# 2. 扫签名
python3 tools/wx_sign_scan.py /tmp/wx -o data/wx_sign_spec.json

# 3. 看候选（sign 赋值点、hash 调用、key 字面量、hosts）
python3 - <<'PY'
import json; d=json.load(open('data/wx_sign_spec.json'))['spec']
print(json.dumps({k:d[k][:5] for k in ('sign_candidates','hash_calls','secret_literals','hosts')},
                 ensure_ascii=False, indent=1))
PY
```

## 四、算法复刻检查表

拿到 `sign_candidates` 后逐项确认（每条都写进 `data/wx_sign_spec.json` 的 `verified` 段）：

| 项 | 要确认什么 | 常见形态 |
|---|---|---|
| 参与字段 | 是全参数，还是白名单 | `md5(JSON.stringify(params))` / 排序后拼接 |
| 排序 | 字典序 / 按加入顺序 | `Object.keys(o).sort()` |
| 盐 | 有无固定 key 后缀/前缀 | `+ "&key=xxxx"` |
| 编码 | UTF-8 / GBK、是否 URL encode | 中文参数是坑 |
| 大小写 | 摘要输出大写还是小写 | 服务端多要求小写 |
| 时间戳 | 秒 / 毫秒 / 是否参与签名 | `Run/getTimestampV278` 说明客户端时间不可信 |
| 信封加密 | AES 模式/CBC 的 iv 来源 | CBC + 固定 iv 或随机 iv 前置 |

## 五、与 4.3.1 的对齐表（待填）

| 项 | 小程序取值 | 4.3.1 取值 | 差异处理 |
|---|---|---|---|
| 网关 host | `[WX_HOST]` | `api.lptiyu.com` / `api2.lptiyu.com` | [WX_HOST_ALIAS] |
| `app_version` | `[WX_APP_VERSION]` | `4.3.1` | 按受众端分别传 |
| `ostype` | `[WX_OSTYPE]` | `[APP_OSTYPE]` | 见 param_key_evidence |
| 开始跑步 | `[WX_BEFORE_RUN_PATH]` | `Run2/beforeRunV260` | 路径可能不同，参数键一致 |
| 结束跑步 | `[WX_STOP_RUN_PATH]` | `Run/stopRunV278` | 同上 |
| OSS 签名 | `[WX_OSS_PATH]` | `Report/getOssSign` | [WX_OSS_SHAPE] |
| 签名参与集 | `[WX_SIGN_FIELDS]` | 待复刻 | 以小程序为准 |
| `sign` 算法 | `[WX_SIGN_ALG]` | 同 | 大小写/盐需实测 |

## 六、旁证：本机已有一份抓包器

`~/Downloads/LePaoToken-macos (5)/LePaoToken.app` 是 PyInstaller 打包的 mitmproxy 抓包 GUI：

- 解包后入口 `capture_gui.pyc`，内置 `mitmproxy` + `token_addon`（stub，指向外部 `RunForge`）
- 只代理 `lepao.ctbu.edu.cn`（`^(?!.*lepao\.ctbu\.edu\.cn).*$` 作为排除规则），
  捕获字段为 `blob`（URL-encoded base64 的 AES 密文）、`url`、`src`、`captured_at`
- 输出 `~/Downloads/lepao_captured_token.json`，并用 `--server https://lepao.codexi.cn` 做 token 转换

⇒ 【推断】该校入口的载荷是 AES 密文，**解密在服务端**（`lepao.codexi.cn`）；
所以小程序/网页侧的明文算法只覆盖 `sign` 与一般参数，AES key 仍属服务端能力。
这与 4.3.1 APK 的 VData 加密是两套东西，别混用。

## 七、验收标准

1. `data/wx_sign_spec.json` 的 `sign_candidates` 里能定位到唯一的 `sign=` 赋值点
2. 用该算法重算本地构造的 `(params, timestamp)`，与抓包里同一请求的 `sign` 逐字节一致
3. `client/lepao_client.py` 的三处 TODO 填完，`--dry-run` 打印的计划与真实请求只差不确定字段
4. 单次 `Run2/beforeRunV260` 返回非签名错误（成功或业务错误码），即视为签名链路打通