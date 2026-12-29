#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""把 epg_aux.xml 的 channel/programme 合并进目标 XMLTV（就地、不重复）"""
import sys, re, io

fin, aux = sys.argv[1], sys.argv[2]
ft = io.open(fin, encoding="utf-8", errors="replace").read()
at = io.open(aux, encoding="utf-8", errors="replace").read()

aux_ch = re.findall(r'(  <channel id="[^"]+">.*?</channel>)', at, re.S)
aux_pr = re.findall(r'(  <programme .*?</programme>)', at, re.S)

have = set(re.findall(r'<channel id="([^"]+)"', ft))
add_ch = []
for c in aux_ch:
    m = re.search(r'<channel id="([^"]+)"', c)
    if m and m.group(1) not in have:
        add_ch.append(c)
        have.add(m.group(1))

exist = set()
for m in re.finditer(r'<programme start="([^"]+)" stop="[^"]+" channel="([^"]+)"', ft):
    exist.add((m.group(2), m.group(1)))

new_pr = []
for p in aux_pr:
    m = re.search(r'<programme start="([^"]+)"[^>]*channel="([^"]+)"', p)
    if not m:
        continue
    k = (m.group(2), m.group(1))
    if k in exist:
        continue
    exist.add(k)
    new_pr.append(p)

block = "\n".join(add_ch + new_pr)
t = ft.replace("</tv>", block + "\n</tv>", 1) if block else ft
io.open(fin, "w", encoding="utf-8").write(t)
print("[aux-merge] +channel=%d +programme=%d" % (len(add_ch), len(new_pr)))
