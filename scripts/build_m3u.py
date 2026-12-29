#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""build_m3u.py —— 生成三合一 M3U，并在每条后附运营商原始地址注释。

每条会多一行 `# 原始: ...`（播放器会忽略 # 行，纯给人看）：
  直播 → rtp://<组播>              （运营商未封装的原始真源）
  时移/回看 → 需实时 authorize，用 /cgi-bin/rawurl?code= 查看原文
"""
import json, re

LIVE = "/www/iptv/live-channels.json"
RECALL = "/etc/iptv_studio/recall_master.json"
OUT = "/www/iptv/full.m3u"
BASE = "http://192.168.66.2"

live = json.load(open(LIVE, encoding="utf-8"))
recall = json.load(open(RECALL, encoding="utf-8"))
recall_codes = set(str(e.get("code", "")) for e in recall)

lines = ["#EXTM3U"]
lines.append("# 由 build_m3u.py 生成：直播/时移/回看三合一，共 %d 台直播 + %d 台带时移回看"
             % (len(live), len(recall_codes)))
lines.append("# 每条下面的 # 原始: 是运营商侧地址，直播为原始组播 rtp://，时移/回看需实时鉴权")

for e in live:
    title = e.get("title") or e.get("num")
    grp = e.get("group") or ""
    url = e.get("url") or ""
    cid = str(e.get("id") or "")
    lines.append('#EXTINF:-1 group-title="直播·%s",%s' % (grp, title))
    lines.append(url)
    m = re.search(r"/udp/(\d+\.\d+\.\d+\.\d+:\d+)", url)
    lines.append("# 原始组播: rtp://%s" % (m.group(1) if m else "?"))

for e in recall:
    code = str(e.get("code") or "")
    title = e.get("title") or e.get("num")
    grp = e.get("group") or ""
    if not code.isdigit():
        continue
    lines.append('#EXTINF:-1 group-title="时移·%s",%s' % (grp, title))
    lines.append("%s/cgi-bin/shiftrecall?code=%s&off=600" % (BASE, code))
    lines.append("# 运营商原始: 先 authorize 拿 TVOD rtsp，再把 playseek 改写为「now-off - now」")
    lines.append("# 实时地址: %s/cgi-bin/rawurl?code=%s&off=600" % (BASE, code))

for e in recall:
    code = str(e.get("code") or "")
    title = e.get("title") or e.get("num")
    grp = e.get("group") or ""
    if not code.isdigit():
        continue
    lines.append('#EXTINF:-1 group-title="回看·%s",%s' % (grp, title))
    lines.append("%s/cgi-bin/recalllast?code=%s&days=3" % (BASE, code))
    lines.append("# 运营商原始: rtsp://10.1.0.6/TVOD/...?playseek=<节目起>-<节目止>&accountinfo=<鉴权串>")
    lines.append("# 实时地址: %s/cgi-bin/rawurl?code=%s" % (BASE, code))

open(OUT, "w", encoding="utf-8").write("\n".join(lines) + "\n")
print("写入 %s：%d 行" % (OUT, len(lines)))
