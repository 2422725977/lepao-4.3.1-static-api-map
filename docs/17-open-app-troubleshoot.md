# 17 手机点不开 App：加固包对 root 环境的自保护（怎么绕）

## 一、现象与证据（LG G8，Android 12，Magisk 30 有 root）

```
E UniverseSecNo2: [hit] No2
I ActivityManager: Process com.lptiyu.tanke (pid 12432) has died: fg  TOP
I Zygote        : Process 12432 exited due to signal 9 (Killed)
```

每 300~400 ms 起一次、死一次，循环。日志**没有** Java 异常栈 ⇒ 不是崩溃，是**主动退出**
（`Process.killProcess` / native `_exit`）。触发行是 `UniverseSecNo2: [hit] No2` ——
加固 SDK 的风控自检命中（root / 注入 / 系统属性异常），命中即自杀。

已排除的几种可能：

| 假设 | 证据 | 结论 |
|---|---|---|
| 黑屏 = 息屏 | 截图确认桌面可见、`ResumedActivity` 是 SplashActivity | 不是黑屏问题 |
| 我装错了包 | 4.3.1 与商店 4.3.3 **都**在 8 秒内自杀 | 不是版本问题 |
| 缺 native 库 | 两个包的 `lib/arm64/` 都是空/壳藏 | 不是缺库 |
| debuggable 属性 | `resetprop ro.debuggable 1` 后照样自杀（已还原为 0） | 不是这一项 |
| 旧数据残留 | 清数据后（`pm clear`）同样自杀 | 不是残留 |
| Magisk 模块 | 18 个模块全 `disable`，只剩「自动神仙救砖」 | 不是模块注入导致 |

（注：`riru`/`lsposed`/指纹支付模块虽然目录在，但都是 `disable` 状态，**内部可能仍被加载**——见方案 4。）

## 二、结论

这只 App 的加固层在**有 root 的手机上**会自杀。你手机上的它同样点不开，是因为**同一台机器同一套环境**：
Magisk 存在即命中。要让它跑起来，只能「让它看不到 root」，或者「换一台干净的手机」。

## 三、可行方案（按成功率排序）

### 方案 1：换一台没 root 的手机（最稳，5 分钟）

找一台没有 Magisk / 没装 Xposed 的安卓手机：

1. 商店装步道乐跑 → 用微信或 QQ 登录 → 绑定学号；
2. 停在「我的」页（确保已登录、能拉到数据）；
3. 若那台手机能 root → 直接 `bash client/token_extract.sh -p com.lptiyu.tanke`；
   不能 root → 用方案 3（Frida）或方案 4（扫码）。

### 方案 2：把 root 藏起来（同一台 LG G8 也能试）

1. **删掉残留的 hook 模块**（虽然 disable，但 riru/lsposed 目录还在）：
   ```bash
   adb shell su -c 'ls -d /data/adb/modules/riru* /data/adb/modules/*lsposed*'
   adb shell su -c 'mv /data/adb/modules/riru-core /data/adb/modules/riru-core.bak'
   adb shell su -c 'mv /data/adb/modules/riru_lsposed /data/adb/modules/riru_lsposed.bak'
   ```
   然后**重启**。重启会触发「自动神仙救砖」的逻辑，注意别真的变砖（它已救砖 31 次，说明模块经常被禁）。
2. **Magisk → 设置**：
   - 打开「隐藏 Magisk 应用」（随机包名）；
   - 打开 **Zygisk（DenyList 模式）**，把 `com.lptiyu.tanke` 加进 DenyList；
   - 关闭「遵守 DenyList」以外的 hook（如 Zygisk NexT 这类就卸载）。
3. 重启后再点 App。若还 `hit No2` → 用 **Shamiko** 模块（比 DenyList 更强，能隐藏更多 root 痕迹）：
   下载 `Shamiko-v1.x.zip` 刷入，Magisk → DenyList 里勾 com.lptiyu.tanke，重启。
4. root 隐藏成功后，再用 `token_extract.sh` 取 MMKV（`ID` 里可能有 token）。

### 方案 3：不用 root，用真机 + Frida（或抓包）

在一台**没 root** 的手机上装 App 并登录，然后：

```bash
# 需要该手机开启开发者模式 + USB调试；frida-server 推上去
adb push frida-server /data/local/tmp/ && adb shell chmod +x /data/local/tmp/frida-server
adb shell /data/local/tmp/frida-server &
frida -U -f com.lptiyu.tanke -l client/frida_token.js --no-pause
```

它会打印请求体里的 `uid=`/`token=`（登录后刷新一次「我的」页就会出）。

### 方案 4：扫码（不用 root、不装 Frida，但要 App 已登录）

```bash
python3 client/login_alt.py --qr --out /tmp/qr.png   # 起票出二维码
python3 client/login_alt.py --qr --poll              # 手机扫码后轮询到 LOGIN_DONE
```

## 四、如果只想「看它能不能活」——最小验证命令

```bash
adb logcat -c
adb shell am force-stop com.lptiyu.tanke
adb shell am start -n com.lptiyu.tanke/com.lptiyu.tanke.activities.splash.SplashActivity
sleep 6
adb logcat -d | grep -E "UniverseSecNo2|has died|FATAL"
# 看到 [hit] No2 + has died  ⇒ 还在被杀
# 没有这两行且 pid 还在      ⇒ 活了，可以登录
```

## 五、我们真正的目标没变

反编译早做完，接口清单在 `data/endpoints.csv`（347 条）与 `docs/01~12`。
当前唯一缺口 = **一个登录态 token**；它是**设备侧**的问题，不是代码问题。

| 拿到 token 后 | 命令 |
|---|---|
| 验 token 有效 | `LEPAO_UID=… LEPAO_TOKEN=… python3 client/lepao_client.py --school 837 --dry-run` |
| 认领学校 | `python3 client/discover_school.py --student <学号> --password '<密码>' --name 湖北商贸学院 --slug hbsm` |
| 真发一条 | `LEPAO_UID=… LEPAO_TOKEN=… python3 client/lepao_client.py --school hbsm --once` |
