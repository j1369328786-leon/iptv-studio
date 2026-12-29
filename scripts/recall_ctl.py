#!/usr/bin/env python3
# 回看频道开关控制：/cgi-bin/recallctl?action=list | action=save
# 主表 /etc/iptv_studio/recall_master.json，关闭清单 /etc/iptv_studio/recall_off.list
# 输出 /www/iptv/recall-channels.json（回看页与回看节目单按此过滤）
import json, os, sys, urllib.parse

ST = "/etc/iptv_studio"
MASTER = ST + "/recall_master.json"
OFF = ST + "/recall_off.list"
OUT = "/www/iptv/recall-channels.json"
M3U = "/www/iptv/recall.m3u"


def master():
    try:
        return json.load(open(MASTER, encoding="utf-8"))
    except Exception:
        return []


def offs():
    try:
        return [l.strip() for l in open(OFF, encoding="utf-8") if l.strip()]
    except Exception:
        return []


def emit(obj):
    sys.stdout.write("Content-Type: application/json\r\nCache-Control: no-store\r\n\r\n")
    sys.stdout.write(json.dumps(obj, ensure_ascii=False))
    sys.stdout.flush()


def rebuild(off):
    ms = master()
    keep = [c for c in ms if str(c.get("code")) not in off]
    tmp = OUT + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(keep, f, ensure_ascii=False, separators=(",", ":"))
    os.replace(tmp, OUT)
    lines = ["#EXTM3U"]
    for c in keep:
        title = c.get("title") or str(c.get("num", ""))
        grp = "回看-" + (c.get("group") or "其他")
        lines.append('#EXTINF:-1 tvg-id="%s" tvg-name="%s" group-title="%s",%s' % (c.get("code", ""), title, grp, title))
        lines.append(c.get("url") or "")
    mt = M3U + ".tmp"
    with open(mt, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
    os.replace(mt, M3U)
    return len(keep)


q = os.environ.get("QUERY_STRING", "") or ""
act = urllib.parse.parse_qs(q).get("action", ["list"])[0]

if act == "list":
    off = set(offs())
    rows = []
    for c in master():
        rows.append({
            "code": str(c.get("code")),
            "num": str(c.get("num", "")),
            "title": c.get("title") or "",
            "group": c.get("group") or "其他",
            "disabled": str(c.get("code")) in off,
        })
    emit({"ok": True, "total": len(rows), "on": len([r for r in rows if not r["disabled"]]), "channels": rows})
elif act == "save":
    body = sys.stdin.read()
    p = urllib.parse.parse_qs(body)
    skip = p.get("disabled", [""])[0]
    codes = [x.strip() for x in skip.split(",") if x.strip()]
    with open(OFF, "w", encoding="utf-8") as f:
        f.write("\n".join(codes) + ("\n" if codes else ""))
    n = rebuild(set(codes))
    emit({"ok": True, "count": n, "total": len(master())})
else:
    emit({"ok": False, "error": "unknown action"})
