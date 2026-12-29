#!/usr/bin/env python3
"""把 66.2 上抓到的运营商节目单 blob 转成 XMLTV epg.xml。

blob 由 66.2:/tmp/fetch_epg.sh 生成，格式：
  ##CH code|title|num|rtpurl
  ##D code date
  {json 单行}
  ##MISS code title
  ##END
"""
import json
import sys
from datetime import datetime
from xml.sax.saxutils import escape

SRC = sys.argv[1] if len(sys.argv) > 1 else "/tmp/epgblob.txt"
OUT = sys.argv[2] if len(sys.argv) > 2 else "/tmp/epg_operator.xml"
TZ = " +0800"


def xmltv_time(s):
    """'2026-11-20 00:10:00' -> '20261120001000 +0800'"""
    dt = datetime.strptime(s.strip(), "%Y-%m-%d %H:%M:%S")
    return dt.strftime("%Y%m%d%H%M%S") + TZ


def main():
    channels = {}
    order = []
    progs = {}
    misses = []
    cur = None

    with open(SRC, encoding="utf-8", errors="replace") as f:
        for line in f:
            line = line.rstrip("\n")
            if not line:
                continue
            if line.startswith("##CH "):
                code, title, num, url = line[5:].split("|", 3)
                if code not in channels:
                    channels[code] = {"title": title, "num": num, "url": url}
                    order.append(code)
                cur = None
            elif line.startswith("##D "):
                cur = line[4:].split()
            elif line.startswith("##MISS "):
                misses.append(line[7:])
            elif line.startswith("##END"):
                break
            elif cur is not None:
                try:
                    d = json.loads(line)
                except Exception:
                    continue
                code, date = cur
                seen = progs.setdefault(code, set())
                for s in d.get("schedules", []):
                    st, et = s.get("starttime"), s.get("endtime")
                    name = (s.get("programname") or s.get("title") or "").strip()
                    if not st or not et or not name:
                        continue
                    key = (st, et, name)
                    if key in seen:
                        continue
                    seen.add(key)
                    prog = {
                        "start": xmltv_time(st),
                        "stop": xmltv_time(et),
                        "title": name,
                        "desc": (s.get("tags") or "").strip(),
                    }
                    progs.setdefault("__list__" + code, []).append(prog)

    with open(OUT, "w", encoding="utf-8") as f:
        f.write('<?xml version="1.0" encoding="UTF-8"?>\n')
        f.write('<tv generator-info-name="portal-epg">\n')
        for code in order:
            ch = channels[code]
            f.write('  <channel id="%s">\n' % escape(code))
            f.write("    <display-name>%s</display-name>\n" % escape(ch["title"]))
            f.write("  </channel>\n")
        total = 0
        for code in order:
            for p in progs.get("__list__" + code, []):
                f.write('  <programme start="%s" stop="%s" channel="%s">\n'
                        % (p["start"], p["stop"], escape(code)))
                f.write("    <title>%s</title>\n" % escape(p["title"]))
                if p["desc"]:
                    f.write("    <desc>%s</desc>\n" % escape(p["desc"]))
                f.write("  </programme>\n")
                total += 1
        f.write("</tv>\n")

    print("channels=%d programmes=%d misses=%d" % (len(order), total, len(misses)))
    if misses:
        print("MISS:", ", ".join(misses[:12]))


if __name__ == "__main__":
    main()
