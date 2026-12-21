#!/usr/bin/env bash
# token_extract.sh —— 从已登录的乐跑 App 取 uid / access_token（一条命令跑完三条路）
#
# 用法:
#   bash client/token_extract.sh                 # 自动找包名，按 root → run-as → backup 顺序试
#   bash client/token_extract.sh -p com.lptiyu.tanke
#   bash client/token_extract.sh -p com.lptiyu.tanke -o ./dump
#
# 说明:
#   1) root 路径最省事：直接拷 files/mmkv 与 shared_prefs；
#   2) 无 root 时 run-as 只对 debuggable 包有效（正式包会 Permission denied）；
#   3) 都失败时打印 Frida / 抓包 的下一步（client/frida_token.js 已备好）。
set -u

PKG=""
OUT="./lp_dump"
while [ $# -gt 0 ]; do
  case "$1" in
    -p|--package) PKG="$2"; shift 2 ;;
    -o|--out)     OUT="$2"; shift 2 ;;
    -h|--help)    sed -n '2,12p' "$0"; exit 0 ;;
    *) echo "未知参数: $1"; exit 2 ;;
  esac
done

say() { printf '\033[36m%s\033[0m\n' "$*"; }
warn() { printf '\033[33m%s\033[0m\n' "$*"; }

command -v adb >/dev/null 2>&1 || { warn "没有 adb：brew install --cask android-platform-tools"; exit 3; }

DEV=$(adb devices | awk 'NR>1 && $2=="device"{print $1; exit}')
[ -z "$DEV" ] && { warn "没有已授权的设备/模拟器：adb devices 为空"; exit 3; }
say "设备: $DEV"

if [ -z "$PKG" ]; then
  say "搜索包名…"
  PKG=$(adb -s "$DEV" shell pm list packages 2>/dev/null \
        | sed 's/^package://' | grep -iE 'lptiyu|lepao|tanke|runmefit' | head -1)
  [ -z "$PKG" ] && { warn "没找到乐跑相关包，请手动 -p <包名>"; exit 3; }
fi
say "包名: $PKG"

mkdir -p "$OUT"
TMPD="/sdcard/lp_tmp"
adb -s "$DEV" shell rm -rf "$TMPD" >/dev/null 2>&1
adb -s "$DEV" shell mkdir -p "$TMPD" >/dev/null 2>&1

got=0

# ---------- 路 1: root ----------
if adb -s "$DEV" shell "su -c id" 2>/dev/null | grep -q "uid=0"; then
  say "路① root 拷贝…"
  adb -s "$DEV" shell "su -c 'cp -r /data/data/$PKG/files/mmkv $TMPD/ 2>/dev/null; cp -r /data/data/$PKG/shared_prefs $TMPD/ 2>/dev/null; chmod -R 777 $TMPD'" >/dev/null 2>&1
  adb -s "$DEV" pull "$TMPD/." "$OUT/" >/dev/null 2>&1 && got=1
else
  warn "路① 无 root，跳过"
fi

# ---------- 路 2: run-as（debuggable） ----------
if [ "$got" -eq 0 ]; then
  if adb -s "$DEV" shell "run-as $PKG ls files/mmkv" >/dev/null 2>&1; then
    say "路② run-as 拷贝…"
    adb -s "$DEV" shell "run-as $PKG tar -cf - files/mmkv shared_prefs 2>/dev/null" > "$OUT/pkg.tar" 2>/dev/null
    tar -xf "$OUT/pkg.tar" -C "$OUT" 2>/dev/null && got=1
  else
    warn "路② run-as 不可用（非 debuggable 包）"
  fi
fi

# ---------- 路 3: 备份（Android 9 及以下有效） ----------
if [ "$got" -eq 0 ]; then
  say "路③ adb backup 尝试…"
  adb -s "$DEV" backup -f "$OUT/lp.ab" -noapk "$PKG" >/dev/null 2>&1
  if [ -s "$OUT/lp.ab" ]; then
    dd if="$OUT/lp.ab" bs=1 skip=24 2>/dev/null | (gzip -dc 2>/dev/null || zlib-flate -uncompress 2>/dev/null) > "$OUT/lp.tar" 2>/dev/null
    if tar -tf "$OUT/lp.tar" >/dev/null 2>&1; then
      mkdir -p "$OUT/backup" && tar -xf "$OUT/lp.tar" -C "$OUT/backup" 2>/dev/null && got=1
    fi
  fi
  [ "$got" -eq 0 ] && warn "路③ 备份为空或格式不支持（Android 10+ 常见）"
fi

echo
if [ "$got" -eq 1 ]; then
  say "已导出到 $OUT，开始抓关键字…"
  { strings -a "$OUT"/* 2>/dev/null; find "$OUT" -type f -exec strings -a {} + 2>/dev/null; } \
    | grep -aiE 'accessToken|access_token|refreshToken|refresh_token|"uid"|uid=|openid|loginOpenid' \
    | sort -u | head -60
  echo
  say "把上面出现的长串（≥16 位）作为 --token，数字 uid 作为 --uid："
  echo "  LEPAO_UID=<uid> LEPAO_TOKEN=<token> python3 client/lepao_client.py --school hbsm --dry-run"
  echo "  LEPAO_UID=<uid> LEPAO_TOKEN=<token> python3 client/lepao_client.py --school hbsm --once"
else
  warn "三条路都没成，改用动态取证（App 已登录、进程在跑）："
  echo "  frida -U -f $PKG -l client/frida_token.js --no-pause"
  echo "  # 然后在 App 里下拉刷新「我的」页，token 会打印出来"
  echo "  # 说明见 docs/14-thirdparty-login.md"
fi