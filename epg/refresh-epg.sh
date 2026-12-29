#!/bin/sh
# 66.2 本地每日节目单刷新
# 数据源：①运营商门户 10.1.65.43（内网直连） ②公开源 e.xml/pp.xml（经本机 mihomo 7890） ③静态 fallback
D=/root/epg
OUT=/www/iptv
LOG=/var/log/epg-refresh.log
ip route add 10.1.0.0/16 via 10.137.128.1 dev eth2 metric 300 2>/dev/null
cd "$D" || exit 1
python3 - <<'PY2'
import json
d=json.load(open('/www/iptv/live-channels.json',encoding='utf-8'))
rows=['%s|%s|%s|%s'%(str(c.get('id','')),c.get('title',''),c.get('num',''),c.get('url','')) for c in d if len(str(c.get('id','')))==32]
open('/root/epg/codes.txt','w',encoding='utf-8').write('\n'.join(rows)+'\n')
PY2
echo "[$(date '+%F %T')] start" >> $LOG

python3 fetch-portal-epg.py >> $LOG 2>&1 || { echo "[$(date '+%F %T')] fetch failed, keep old" >> $LOG; exit 1; }
python3 epg-from-portal.py "$D/epgblob.txt" "$D/epg_operator.xml" >> $LOG 2>&1 || { echo "[$(date '+%F %T')] xmltv failed" >> $LOG; exit 1; }

if python3 public-epg.py "$D/epg_public.xml" >> $LOG 2>&1; then
  python3 merge-epg.py "$D/epg_operator.xml" "$D/epg_public.xml" "$D/epg_step1.xml" >> $LOG 2>&1 || cp "$D/epg_operator.xml" "$D/epg_step1.xml"
else
  echo "[$(date '+%F %T')] public-epg skipped, operator only" >> $LOG
  cp "$D/epg_operator.xml" "$D/epg_step1.xml"
fi
python3 merge-epg.py "$D/epg_step1.xml" "$D/epg-fallback.xml" "$D/epg_final.xml" >> $LOG 2>&1 || { echo "[$(date '+%F %T')] merge failed" >> $LOG; exit 1; }
python3 epg-aux.py "$D/epg_aux.xml" >> $LOG 2>&1 && python3 merge-aux-epg.py "$D/epg_final.xml" "$D/epg_aux.xml" >> $LOG 2>&1 || echo "[$(date '+%F %T')] aux epg failed, continue" >> $LOG

if python3 fetch-replay-epg.py "$D/epg_replay.xml" >> $LOG 2>&1; then
  python3 add-replay-epg.py "$D/epg_final.xml" "$D/epg_replay.xml" >> $LOG 2>&1
fi
N=$(grep -c '<programme ' "$D/epg_final.xml" 2>/dev/null)
if [ "${N:-0}" -lt 2000 ]; then echo "[$(date '+%F %T')] too few programmes: $N, keep old" >> $LOG; exit 1; fi
cp "$OUT/epg.xml" "$OUT/epg.xml.prev" 2>/dev/null
cat "$D/epg_final.xml" > "$OUT/epg.xml"
python3 build-epg-pack.py "$D/epg_final.xml" "$D/epg-pack.json" >> $LOG 2>&1
P=$(python3 -c "import json;print(len(json.load(open('$D/epg-pack.json'))))" 2>/dev/null)
if [ "${P:-0}" -lt 50 ]; then echo "[$(date '+%F %T')] pack too small: $P, keep old pack" >> $LOG; else cp "$D/epg-pack.json" "$OUT/epg-pack.json"; fi
python3 recall-index.py >> $LOG 2>&1 && cp "$D/recall-channels.json" "$OUT/recall-channels.json" || echo "[$(date '+%F %T')] recall skipped" >> $LOG
echo "[$(date '+%F %T')] done programmes=$N pack_channels=$P" >> $LOG
