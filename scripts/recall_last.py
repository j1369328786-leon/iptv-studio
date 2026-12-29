#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""最近一档回看：recall_last.py <channel_code> [days]

取该频道最近一档已播完的节目，向运营商 authorize 拿 TVOD rtsp 地址，
从节目开头播放（URL 自带 playseek=节目起止）。输出纯 MPEG-TS。
"""
import datetime
import importlib.util
import json
import sys
import urllib.request

_spec = importlib.util.spec_from_file_location("rr", "/usr/bin/recall_relay.py")
rr = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(rr)

EPG = "10.1.65.43"


def sched(code, date):
    try:
        u = "http://%s/schedules/%s_%s.json" % (EPG, code, date)
        d = json.loads(urllib.request.urlopen(u, timeout=8).read().decode("utf-8", "ignore"))
        return d.get("schedules") or []
    except Exception:
        return []


def main():
    code = sys.argv[1] if len(sys.argv) > 1 else ""
    days = 3
    try:
        days = int(sys.argv[2]) if len(sys.argv) > 2 else 3
    except ValueError:
        days = 3
    if not code.isdigit() or len(code) > 32:
        return
    now = datetime.datetime.now()
    best = None
    for k in range(days):
        day = (now - datetime.timedelta(days=k)).strftime("%Y%m%d")
        for p in sched(code, day):
            try:
                e = datetime.datetime.strptime(p["endtime"], "%Y-%m-%d %H:%M:%S")
            except Exception:
                continue
            if e > now - datetime.timedelta(seconds=120):
                continue
            if best is None or e > best[0]:
                best = (e, p["code"])
    if not best:
        return
    url = rr.authorize(best[1])
    if not url:
        return
    try:
        rtsp = rr.Rtsp(url)
        if "200" not in rtsp.describe():
            return
        _, _, leftover = rtsp.setup_play(0)
        rr.iter_ts(rtsp, leftover)
    except Exception as exc:
        print("recall_last error: %s" % exc, file=sys.stderr)


if __name__ == "__main__":
    main()
