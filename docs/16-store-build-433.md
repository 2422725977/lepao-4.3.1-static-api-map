# 16 商店版（4.3.3）与样本（4.3.1）的关系：这台手机上是加固包，跑不动

## 一、事实（LG G8 / Android 12 / Magisk，实测）

| 项 | 样本 4.3.1 | 商店版 4.3.3 |
|---|---|---|
| 大小 | 183,846,804 B | 133,044,116 B |
| classes.dex | 4 个壳类 | **只有一个 dex，58 MB，且仍是加固** |
| 加固 | VMP 壳（`ivmp` 加密资产） | **com.kiwivm.security.StubApplication**（dex 尾部是加密段） |
| native 库 | — | `lib/arm64-v8a/` 为空目录（壳把 so 藏起来了） |
| 启动结果 | `signal 9`，每 400ms 重启 | 同样 `signal 9`，**启动即被杀** |

安装后日志（关键几行）：

```
I MMKV   : ... root dir: /data/user/0/com.lptiyu.tanke/files/mmkv
I MMKV   : loaded [ID] with 6 key-values
D HelpShopAppUtil: APP_KEY = ****
E UniverseSecNo2: [hit] No2          ← 加固/风控命中（root 环境）
I ActivityManager: Process ... (pid 17243) has died: fg  TOP
I Zygote : Process 17243 exited due to signal 9 (Killed)
```

⇒ **两台包都跑不起来**，而且原因不是「黑屏」：是进程被 `kill -9`（自己退出或风控杀）。

## 二、MMKV 里有什么（root 已读，`adb shell su -c cp`）

```
/data/user/0/com.lptiyu.tanke/files/mmkv/ID       → 只有 APP_KEY / appName / 版本 / 屏幕尺寸
/data/user/0/com.lptiyu.tanke/files/mmkv/setting  → third_login=0、isSplashRun=1
/data/user/0/com.lptiyu.tanke/shared_prefs/       → 空
```

**没有 token**：当前还没登录成功过（`third_login=0`）。所以「从 MMKV 拷贝 token」这条路
必须先让 App **在真机上登录成功一次**，而加固包在这台机器上直接自杀。

## 三、为什么这台机器跑不动（判断 + 证据）

- `UniverseSecNo2: [hit] No2`：加固/风控的自检命中（root/Magisk/hook）；
- `signal 9` 且无 Java 异常栈：不是崩溃，是**主动退出**（`Process.killProcess` 或 native abort）；
- 时间点：MMKV 初始化完、`HelpShopAppUtil` 打日志之后立刻死 → 早于登录 UI；
- 结论：**这是加固包在 root 设备上的自我保护**，不是你手机的问题。

## 四、那 token 还能不能拿：能，但你得用「跑得动的那台」

| 方案 | 前提 | 命令 |
|---|---|---|
| **A. root 手机直接拷**（最省事） | 你的手机 App 能正常登录并停在我的/首页 | `bash client/token_extract.sh -p com.lptiyu.tanke` |
| **B. Frida 挂已登录进程** | 同上 | `frida -U -f com.lptiyu.tanke -l client/frida_token.js` |
| **C. 扫码** | 你的 App 已登录，且我能探到 QR 状态接口 | `python3 client/login_alt.py --qr --poll` |

⚠️ 注意：A/B 都要求**那台设备上的 App 是能启动的**。如果它同样是加固包在 root 机上自杀，
就需要：Magisk 里开 DenyList / Shamiko 隐藏 root 后再试，或者直接用**未 root 的日常手机**（B/C 需要）。

## 五、我这边的动作记录

- 已从设备导出商店版 `4.3.3` 到 `/tmp/lp433.apk`（133 MB），确认仍是加固包（`StubApplication`）；
- 已确认 `Login/RefreshToken`、`Login/getCodeV300`、`Login/quickLoginV339`、`Login/quickAuthStudent`、
  `UserAccount/getQRCodeInfo` 在 4.3.3 里**同样存在**（与 4.3.1 一致）；
- 已确认 4.3.3 里**没有** `loginByPwd` / `loginByCode` 字符串 —— 说明 `WpLogin/loginByPwd` 是
  服务端预鉴权方法（之前探到「参数错误」= 存在），客户端走的不是这个名字；
- 测试机上 4.3.1 壳包已卸载；4.3.3 保留（未登录状态下无残留数据）。
