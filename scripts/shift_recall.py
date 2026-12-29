#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""时移取流（复用回看链）：shift_recall.py <channel_code> <off_seconds>

向运营商 authorize 申请该频道一个已播节目的 TVOD rtsp 地址，
再把 URL 里的 playseek 改写成 [now-off, now]，即"从现在往前 off 秒开始播"。
输出纯 MPEG-TS 到 stdout。
"""
import datetime
import importlib.util
import json
import re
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


def pick_cids(code, target, per_day=4):
    """按天收集候选节目 cid：今天取离目标最近的若干，再补昨天/前天的，避免今天被全部拒绝时无路可走。"""
    now = datetime.datetime.now()
    days = [now.strftime("%Y%m%d")]
    for k in range(1, 3):
        days.append((now - datetime.timedelta(days=k)).strftime("%Y%m%d"))
    out = []
    for day in days:
        cands = []
        for p in sched(code, day):
            try:
                e = datetime.datetime.strptime(p["endtime"], "%Y-%m-%d %H:%M:%S")
            except Exception:
                continue
            if e <= now - datetime.timedelta(seconds=60):
                cands.append((abs((e - target).total_seconds()), p["code"]))
        cands.sort()
        for c in cands[:per_day]:
            if c[1] not in out:
                out.append(c[1])
        if len(out) >= per_day * 2:
            break
    return out


def main():
    code = sys.argv[1] if len(sys.argv) > 1 else ""
    try:
        off = int(float(sys.argv[2])) if len(sys.argv) > 2 else 0
    except ValueError:
        off = 0
    if not code.isdigit() or len(code) > 32:
        return
    now = datetime.datetime.now()
    target = now - datetime.timedelta(seconds=max(0, off))
    url = ""
    for cid in pick_cids(code, target):
        url = rr.authorize(cid)
        if url:
            break
    if not url:
        return
    s = target.strftime("%Y%m%d%H%M%S")
    e = now.strftime("%Y%m%d%H%M%S")
    url = re.sub(r"playseek=[^&]*", "playseek=%s-%s" % (s, e), url)
    try:
        rtsp = rr.Rtsp(url)
        if "200" not in rtsp.describe():
            return
        _, _, leftover = rtsp.setup_play(0)
        rr.iter_ts(rtsp, leftover)
    except Exception as exc:
        print("shift_recall error: %s" % exc, file=sys.stderr)


if __name__ == "__main__":
    main()
