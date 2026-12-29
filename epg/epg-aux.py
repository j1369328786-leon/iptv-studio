#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""备用 EPG 源：epg.112114.xyz 单频道接口（支持指定日期）
补齐运营商门户与公共源都不提供的频道：重温经典/法治天地/游戏风云/生活时尚/金色学堂/海南卫视
抓取「今天 + 明天」两天，避免凌晨刷新前的节目单空窗
"""
import sys, re, json, subprocess, datetime

PROXY = "http://127.0.0.1:7890"
API = "https://epg.112114.xyz/"

# (查询名, 最终 channel id, 期望 channel_name)
TARGETS = [
    ("重温经典频道", "pub-重温经典", "重温经典"),
    ("法治天地频道", "pub-法治天地", "法治天地"),
    ("游戏风云",     "pub-游戏风云", "游戏风云"),
    ("生活时尚",     "pub-生活时尚", "生活时尚"),
    ("金色学堂",     "pub-金色学堂", "金色学堂"),
    ("海南卫视",     "00000001000000050000000000000659", "海南卫视"),
]

def esc(s):
    return (s or "").replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace('"', "&quot;")

def norm_date(s):
    s = (s or "").strip()
    if re.match(r"^\d{8}$", s):
        return "%s-%s-%s" % (s[:4], s[4:6], s[6:8])
    return s

def ts(date86, hm, plus_day=0):
    d = date86.replace("-", "")
    if plus_day:
        d = (datetime.datetime.strptime(date86, "%Y-%m-%d")
             + datetime.timedelta(days=plus_day)).strftime("%Y%m%d")
    h, m = hm.split(":")[:2]
    return "%s%s%s00 +0800" % (d, h, m)

def fetch(name, date86):
    r = subprocess.run(["curl", "-s", "-G", "-x", PROXY, "-m", "30",
                        "--data-urlencode", "ch=" + name,
                        "--data-urlencode", "date=" + date86, API], capture_output=True)
    if r.returncode != 0:
        return None
    try:
        return json.loads(r.stdout.decode("utf-8", "replace"))
    except Exception:
        return None

out = ['<?xml version="1.0" encoding="UTF-8"?>',
       '<tv generator-info-name="epg-aux(112114)">']
declared = set()
total = 0
today = datetime.datetime.now()
for off in (0, 1):
    d86 = (today + datetime.timedelta(days=off)).strftime("%Y-%m-%d")
    for qname, cid, expect in TARGETS:
        d = fetch(qname, d86)
        if not d:
            print("[aux] %s %s 抓取失败" % (qname, d86))
            continue
        got = (d.get("channel_name") or "").strip()
        if got != expect:
            print("[aux] %s 名称不符(返回:%s) 跳过" % (qname, got))
            continue
        base = norm_date(d.get("date")) or d86
        eps = d.get("epg_data") or []
        if cid not in declared:
            out.append('  <channel id="%s">\n    <display-name>%s</display-name>\n  </channel>' % (cid, esc(expect)))
            declared.add(cid)
        n = 0
        for e in eps:
            st = (e.get("start") or "").strip()
            en = (e.get("end") or "").strip()
            ti = (e.get("title") or "").strip()
            if not st or not en or not ti:
                continue
            day = 1 if en <= st else 0
            desc = (e.get("desc") or "").strip()
            body = '  <programme start="%s" stop="%s" channel="%s">\n    <title lang="zh">%s</title>' % (
                ts(base, st), ts(base, en, day), cid, esc(ti))
            if desc:
                body += '\n    <desc lang="zh">%s</desc>' % esc(desc)
            body += '\n  </programme>'
            out.append(body)
            n += 1
        total += n
        print("[aux] %s %s -> %s : %d 条" % (expect, base, cid, n))
out.append('</tv>')
open(sys.argv[1], "w", encoding="utf-8").write("\n".join(out) + "\n")
print("[aux] total=%d" % total)
