#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""raw_url.py <频道code> [off_sec]

把该频道在运营商侧的三条原始地址全部吐出来（JSON）：
  live   —— 原始组播 rtp://（组播真源，未过 udpxy）
  recall —— authorize 返回的 TVOD rtsp 原文（回看用，playseek 是那段节目的真实区间）
  shift  —— 把上一条的 playseek 改写成 [now-off, now]（时移用）

只读展示，不取流、不占会话锁以外的任何东西。
"""
import datetime
import importlib.util
import json
import os
import re
import sys

_spec = importlib.util.spec_from_file_location("rr", "/usr/bin/recall_relay.py")
rr = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(rr)

EPG = "10.1.65.43"
LIVE = "/www/iptv/live-channels.json"
RECALL = "/etc/iptv_studio/recall_master.json"


def sched(code, date):
    import urllib.request
    try:
        u = "http://%s/schedules/%s_%s.json" % (EPG, code, date)
        d = json.loads(urllib.request.urlopen(u, timeout=8).read().decode("utf-8", "ignore"))
        return d.get("schedules") or []
    except Exception:
        return []


def pick_cid(code, target, per_day=4):
    """取离 target 最近、且已播完的若干节目 cid（跨今天/昨天/前天）。"""
    out = []
    now = datetime.datetime.now()
    for k in range(3):
        day = (now - datetime.timedelta(days=k)).strftime("%Y%m%d")
        ps = sched(code, day)
        done = []
        for p in ps:
            try:
                e = datetime.datetime.strptime(p["endtime"], "%Y-%m-%d %H:%M:%S")
            except Exception:
                continue
            if e > now - datetime.timedelta(seconds=120):
                continue
            done.append((e, p.get("code")))
        done.sort(key=lambda x: x[0], reverse=True)
        for _, c in done[:per_day]:
            if c and c not in out:
                out.append(c)
    return out


def _parse(argv):
    """支持两种调用：raw_url.py <code> [off]  或  raw_url.py "code=..&off=.."（CGI 传 QUERY_STRING）"""
    q = argv[1].strip() if len(argv) > 1 else ""
    if "=" in q:
        import urllib.parse
        d = urllib.parse.parse_qs(q)
        code = (d.get("code") or [""])[0].strip()
        offs = (d.get("off") or ["600"])[0]
    else:
        code = q
        offs = argv[2] if len(argv) > 2 else "600"
    try:
        off = max(0, min(7200, int(float(offs))))
    except Exception:
        off = 600
    return code, off


def main():
    code, off = _parse(sys.argv)
    if not code or not code.isdigit():
        print(json.dumps({"ok": False, "msg": "code 必须是数字"}, ensure_ascii=False))
        return

    res = {"ok": True, "code": code, "off": off}

    # 1) 直播原始组播
    try:
        for e in json.load(open(LIVE, encoding="utf-8")):
            if str(e.get("id", "")) == code or str(e.get("num", "")) == code:
                res["title"] = e.get("title")
                res["group"] = e.get("group")
                u = e.get("url") or ""
                res["udpxy"] = u
                m = re.search(r"/udp/(\d+\.\d+\.\d+\.\d+:\d+)", u)
                if m:
                    res["live"] = "rtp://" + m.group(1)
                break
    except Exception as exc:
        res["liveErr"] = str(exc)

    # 2) 回看里的记录（判断这个台有没有回看资格）
    try:
        for e in json.load(open(RECALL, encoding="utf-8")):
            if str(e.get("code", "")) == code:
                res["title"] = res.get("title") or e.get("title")
                res["group"] = res.get("group") or e.get("group")
                break
    except Exception:
        pass

    # 3) 原始回看 rtsp + 时移改写
    cids = pick_cid(code, datetime.datetime.now())
    if not cids:
        res["recall"] = ""
        res["recallErr"] = "该频道没有已播完的节目（无节目单或不支持回看）"
    else:
        url = ""
        used = ""
        for c in cids[:6]:
            url = rr.authorize(c)
            if url:
                used = c
                break
        if not url:
            res["recallErr"] = "authorize 返回空（运营商侧拒答：机顶盒在播或瞬时限制），已试 %d 个节目" % min(6, len(cids))
        else:
            now = datetime.datetime.now()
            s = (now - datetime.timedelta(seconds=off)).strftime("%Y%m%d%H%M%S")
            e2 = now.strftime("%Y%m%d%H%M%S")
            res["cid"] = used
            res["recall"] = url
            res["shift"] = re.sub(r"playseek=[^&]*", "playseek=%s-%s" % (s, e2), url)
            res["shiftSeek"] = "%s-%s" % (s, e2)

    print(json.dumps(res, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print(json.dumps({"ok": False, "msg": str(exc)}, ensure_ascii=False))
