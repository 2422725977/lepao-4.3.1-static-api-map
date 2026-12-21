# 15 这只 4.3.1 包是「壳包」：真机启动即自我退出（实测）

## 一、现象（LG G8 / Android 12 / Magisk root，装完立刻启动）

```
I MMKV    : <MMKV.cpp:225::initializeMMKV> root dir: /data/user/0/com.lptiyu.tanke/files/mmkv
E LoadedApk: java.lang.ClassNotFoundException: Didn't find class "com.lptiyu.tanke.lp"
I ActivityManager: Process com.lptiyu.tanke (pid 14938) has died: fg  TPSL
I Zygote  : Process 14938 exited due to signal 9 (Killed)
```

随后进入**重启循环**（每 ~400ms 起一次、MMKV 初始化一次、立即被杀）。

## 二、原因

- `classes.dex` 只有 **4 个类**（壳），真 dex 在 `assets/` 里被加密（magic `ivmp`，见 b1–b14）；
- `Application` 类名 `com.lptiyu.tanke.lp` **不在 dex 里** —— 它应当由 native 壳在运行时解壳后再注册；
- 壳在 Android 12 + root 环境解壳失败（常见于：检测到 Magisk、校验 APK 签名与实际不符、或依赖 native 解壳后 `DexClassLoader` 加载失败），进程被自己 `killProcess` → signal 9。

⇒ 结论：**这只 APK 不能当「可运行的客户端」用**，只能当静态样本（我们前面全部接口证据正是从它里面挖出来的）。
你要登录/抓 token，必须用**应用商店下发的那只完整包**（你手机上现在跑得动的那只）。

## 三、对我们流程的影响

| 事项 | 结论 |
|---|---|
| 静态取证（接口/密钥/封套/轨迹模板） | 不受影响，已全部拿到 |
| 在这台测试机上「装包→登录→取 token」 | 走不通，壳会自杀 |
| 从**你已经在用的手机**取 token | 可行，`client/token_extract.sh`（root 拷贝）或 `client/frida_token.js` |
| 扫码登录 | 需要你手机上那只真包已登录，扫我起的票 |

## 四、卸载

```bash
adb uninstall com.lptiyu.tanke     # 测试机上的壳包，留着只会循环重启
```
