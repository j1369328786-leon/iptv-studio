#!/usr/bin/env python3
"""通过 66.2 的 SSH 端口转发（127.0.0.1:18081 -> 10.1.65.43:80）抓运营商节目单。

输出 /tmp/epgblob.txt，格式与 66.2 上 fetch_epg.sh 一致，交给 epg-from-portal.py 转 XMLTV。
"""
import concurrent.futures as cf
import datetime
import json
import sys
import urllib.request

import os
BASE = "http://10.1.65.43/schedules/%s_%s.json"
CODES = "/root/epg/codes.txt"
OUT = "/root/epg/epgblob.txt"
DAYS = 8          # 今天往前 8 天
FUTURE = True     # 顺便取明天


def get(url):
    req = urllib.request.Request(url, headers={"Host": "10.1.65.43"})
    try:
        with urllib.request.urlopen(req, timeout=8) as r:
            return r.status, r.read().decode("utf-8", "replace")
    except Exception:
        return 0, ""


def main():
    today = datetime.date.today()
    dates = [(today - datetime.timedelta(days=i)).strftime("%Y%m%d") for i in range(DAYS)]
    if FUTURE:
        dates.append((today + datetime.timedelta(days=1)).strftime("%Y%m%d"))

    chans = []
    for line in open(CODES, encoding="utf-8"):
        p = line.rstrip("\n").split("|")
        if len(p) == 4:
            chans.append(p)

    def probe(ch):
        code = ch[0]
        for c in (code, "0101" + code[8:]):
            st, _ = get(BASE % (c, dates[0]))
            if st == 200:
                return ch, c
        return ch, None

    out = []
    misses = []
    with cf.ThreadPoolExecutor(max_workers=10) as ex:
        for ch, code in ex.map(probe, chans):
            if not code:
                misses.append(ch[1])
                continue
            out.append("##CH %s|%s|%s|%s" % (code, ch[1], ch[2], ch[3]))
            for d in dates:
                st, body = get(BASE % (code, d))
                if st != 200 or not body.startswith("{"):
                    continue
                try:
                    json.loads(body)
                except Exception:
                    continue
                out.append("##D %s %s" % (code, d))
                out.append(body.strip())
    out.append("##END")
    if misses:
        out.insert(0, "##MISS " + " ".join(misses))
    open(OUT, "w", encoding="utf-8").write("\n".join(out) + "\n")
    print("channels=%d miss=%d blob_lines=%d" % (len(chans) - len(misses), len(misses), len(out)))
    if misses:
        print("MISS:", ", ".join(misses[:15]))


if __name__ == "__main__":
    main()
