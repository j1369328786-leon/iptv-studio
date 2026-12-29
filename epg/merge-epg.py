#!/usr/bin/env python3
"""把运营商节目单 XMLTV 与公开源补位片段合并成最终 epg.xml。

合并后还会补齐 channels.m3u 里存在、但两个源都没有节目单的频道（只加空的
<channel> 壳，让播放器能把 tvg-id 对上、显示频道名而不是"未知频道"）。
"""
import re
import sys
import urllib.request
import xml.etree.ElementTree as ET

M3U = "http://127.0.0.1/iptv/channels.m3u"

op_path, fb_path, out_path = sys.argv[1], sys.argv[2], sys.argv[3]
op = ET.parse(op_path).getroot()

have = {c.get("id") for c in op.findall("channel")}
fb = ET.parse(fb_path).getroot()
added_ch = 0
added_pr = 0
progs = {}
for p in fb.findall("programme"):
    progs.setdefault(p.get("channel"), []).append(p)

for c in fb.findall("channel"):
    cid = c.get("id")
    if cid in have:
        continue
    op.append(c)
    have.add(cid)
    added_ch += 1
    for p in progs.get(cid, []):
        op.append(p)
        added_pr += 1

# 补 m3u 里有、节目单里没有的频道（空壳，无 programme）；同名频道已存在则跳过，避免重复条目
stub = 0
skip_same = 0
names = {c.findtext("display-name") for c in op.findall("channel")}
try:
    src = urllib.request.urlopen(M3U, timeout=10).read().decode("utf-8", "ignore")
    for line in src.splitlines():
        if not line.startswith("#EXTINF"):
            continue
        mid = re.search(r'tvg-id="([^"]*)"', line)
        mnm = re.search(r'tvg-name="([^"]*)"', line)
        if not mid or not mid.group(1) or mid.group(1) in have:
            continue
        cid = mid.group(1)
        name = mnm.group(1) if mnm else ""
        if name and name in names:
            skip_same += 1
            continue
        have.add(cid)
        el = ET.SubElement(op, "channel", {"id": cid})
        if name:
            ET.SubElement(el, "display-name").text = name
            names.add(name)
        stub += 1
except Exception as e:
    print("m3u 读取失败，跳过补壳: %s" % e)

ET.indent(op)
with open(out_path, "w", encoding="utf-8") as f:
    f.write('<?xml version="1.0" encoding="UTF-8"?>\n')
    f.write(ET.tostring(op, encoding="unicode") + "\n")
print("merge: +channels=%d +programmes=%d +m3u_stubs=%d total_programmes=%d"
      % (added_ch, added_pr, stub, len(op.findall("programme"))))
