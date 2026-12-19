# 许可与署名（LRL-1.0 合规声明）

本目录下的 `protocol.py`、`track.py`、`oss.py`、`data/真实轨迹_035明文.json` 及由它们导出的
`lepao_client.py` 中的轨迹/上传逻辑，**移植自上游项目**：

- 项目：乐跑协议研究（Lepao Research） · https://github.com/dan-cun/lepao3
- 作者：dan-cun
- 许可证：LRL-1.0（乐跑研究协议 1.0）：仅供学习 · 不可牟利 · 再发布须署名引用原始仓库 · 声明不得删除
- 分发基线：私有仓 `ctbu-lepao` 的 `lepaorun/lepao/`（与上游同源、同许可）

各文件头部的 `lepao-research-notice v1` 声明块原样保留。

## 本衍生版的修改说明（依 LRL-1.0「衍生版须标注修改」）

1. `track.py`
   - 锚点环对齐：`src_ring` 由 `tpl[:n]` 改为按 `len(tpl)//n` 等距抽样（原写法尺度会塌、相位对不齐）。
   - `math_track` 打卡减速：由「每点掷骰」改为「每个打卡点首次经过才减速」，修正均速被压到
     1.8 m/s 的问题（3km 从 25 分钟回到 ~15 分钟）。
   - `build_step_info`：总量收敛改为循环修正，稳定落在 180~360。
   - 模板路径固定为 `client/data/`，移除 PyInstaller（`sys._MEIPASS`）探测分支。
   - 新增 `TRK` 名字对象，便于按 `TRK.parse_jingwei` 形式调用。
2. `oss.py`
   - 抽出 `REFERER` / `UA_ANDROID` 常量；其余表单顺序、policy、boundary 与上游一致。
   - 新增 `REC` 名字对象。
3. `protocol.py`
   - 密钥改为环境变量可覆盖（`LEPAO_AES_KEY/LEPAO_AES_IV/LEPAO_SIGN_KEY`），默认保留上游常量位。
   - 新增 `post_form` / `decode_body` / `V3Client` 的端点方法封装。
4. `lepao_client.py`
   - 由「骨架 + TODO」重写为完整链路：`beforeRunV260 → setRunZone → getTimestampV278 →
     getOssSts → OSS 直传 → stopRunV278[flag] → recordDetailV270 轮询`。
   - 新增 `--engine math|template`、`--distance-km`、`--seed`、`--print-stats`。

本目录内容继续以 **LRL-1.0** 授权；上游以外的本仓库文档与 APK 静态分析部分不受其约束。
