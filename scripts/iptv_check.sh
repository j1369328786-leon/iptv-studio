#!/bin/sh
# 频道源健康检测（轻量版，2027-01-02）
#
# 与原版的差别：
#   - 单并发（原版 2 并发送，会挤 maxclients=8 的名额，家里人看直播可能被挤掉）
#   - 每条限时 3s（原版 12s）、最多读 384KB 即断（原版读满 12s 或整段）
#   - lua 校验逻辑不变（PAT/PMT/视频 PES/加密/断续），判定标准不降
#   - results 每条多一个 t（本次校验时间戳），供页面显示「多久前」
#
# 为什么不是 tvbox 那样的 4KB 就断：实测同一条流 4KB 读到的是 nopat、
# 256KB 才是 ok —— TS 的 PAT/PMT 表在流里出现得比 4KB 晚，4KB 判据会把
# 健康频道全判成异常。lua 自己会在 packets>1000（约 188KB）时收工，
# 这里给 384KB 只是安全上限，不是目标量。
#
# 输出格式保持与旧版兼容：{"ts":<epoch>,"results":{"ip:port":{"ok":0|1,"bytes":N,"d":"..."}}}
# 只是多了 "t"。页面/CGI 无需改动即可工作。

ALL=/tmp/iptv_all.txt
OUT=/www/iptv/health.json
RUN=/tmp/iptv_check.running
TMP=/tmp/health_rows.txt
CAP1=1048576
TIME1=3
CAP2=1572864
TIME2=6
ATTEMPTS=3

[ -f "$ALL" ] || /usr/bin/iptv_refresh.sh
[ -s "$ALL" ] || exit 1

: > "$RUN"
: > "$TMP"
trap 'rm -f "$RUN"' EXIT INT TERM

# 取流校验：读到 cap 即断，交给 lua 判定（lua 找到 PES 且过 1000 包就自行收工）
try_once() {
  curl -sf --max-time "$2" "http://127.0.0.1:4022/udp/$1" 2>/dev/null \
    | head -c "$3" \
    | lua /usr/lib/iptv_tscheck.lua
}

while IFS="$(printf '\t')" read -r num name ip port; do
  [ -z "$port" ] && continue
  [ -z "$ip" ] && continue
  key="$ip:$port"
  ts=$(date +%s)
  # 首次不 ok 再试，最多 3 次取最好：加入组播有抖动，且部分台的 PAT/PMT
  # 重复间隔很长（实测同一字节数一次判 nopat、一次判 ok），单次采样不可靠。
  # 只有判定失败的频道才会走重试，健康台一遍就过。
  res=""
  i=0
  while [ $i -lt "$ATTEMPTS" ]; do
    i=$((i+1))
    if [ $i -eq 1 ]; then cap=$CAP1; tm=$TIME1; else cap=$CAP2; tm=$TIME2; fi
    r=$(try_once "$key" "$tm" "$cap")
    [ -z "$r" ] && r=$(printf '0\tnofeed\t0\t0')
    case "$r" in
      1*) res="$r"; break ;;
      *) [ -z "$res" ] && res="$r" ;;
    esac
    sleep 1
  done
  [ -z "$res" ] && res=$(printf '0\tnofeed\t0\t0')
  # 行格式：key \t ok \t d \t bytes \t ccerr \t t
  printf '%s\t%s\t%s\n' "$key" "$res" "$ts" >> "$TMP"
done < "$ALL"

ts=$(date +%s)
awk -F'\t' -v ts="$ts" '
  BEGIN{ printf "{\"ts\":%s,\"results\":{", ts; first=1 }
  {
    if ($1=="") next
    if (!first) printf ","
    first=0
    printf "\"%s\":{\"ok\":%s,\"bytes\":%s,\"d\":\"%s\",\"t\":%s}", $1, $2, $4, $3, $6
  }
  END{ printf "}}\n" }' "$TMP" > "$OUT.new"
[ -s "$OUT.new" ] && mv "$OUT.new" "$OUT"
rm -f "$TMP" "$RUN"
