#!/usr/bin/env python3
# 从公开源（112114 pp.xml + 51zmt e.xml，经本机 mihomo 7890）补运营商门户没有的频道节目单
import json, re, sys, subprocess, xml.etree.ElementTree as ET
PROXY = "http://127.0.0.1:7890"
SRC = [("e", "http://epg.51zmt.top:8000/e.xml"), ("pp", "https://epg.112114.xyz/pp.xml")]
OUT = sys.argv[1] if len(sys.argv) > 1 else "/root/epg/epg_public.xml"
LIVE = "http://127.0.0.1/iptv/live-channels.json"

def fetch(url, dst):
    r = subprocess.run(["curl", "-sLx", PROXY, "-m", "60", "-o", dst, "-w", "%{http_code}", url],
                       capture_output=True, text=True)
    return r.stdout.strip()

def norm(n):
    n = (n or "").upper().replace("-", "").replace(" ", "").replace("_", "")
    for s in ("高清", "超清", "标清", "HD", "频道"):
        n = n.replace(s, "")
    return n

def cctvkey(n):
    m = re.match(r"CCTV(\d+)(\+)?", norm(n))
    return ("CCTV" + m.group(1) + ("+" if m.group(2) else "")) if m else None

def strip_tail(n):
    n = norm(n)
    for s in ("综艺", "体育", "电影", "电视剧", "新闻", "少儿", "音乐", "纪录", "农业农村"):
        if n.endswith(s):
            n = n[: -len(s)]
    return n

ALIAS = {}
try:
    for _l in open('/etc/iptv_studio/epg_alias.tsv', encoding='utf-8'):
        _a, _b = _l.rstrip(chr(10)).split(chr(9))[:2]
        if _a and _b:
            ALIAS[_a] = _b
except Exception:
    pass

def main():
    live = json.loads(subprocess.run(["curl", "-s", "-m", "10", LIVE], capture_output=True).stdout or b"[]")
    ours = [(str(c.get("id", "")), c.get("title", "")) for c in live if c.get("id")]

    pubs = []  # (prio, cid, display, progs)
    for idx, (tag, url) in enumerate(SRC):
        f = "/tmp/epg_%s.xml" % tag
        code = fetch(url, f)
        if code != "200":
            print("%s 抓取失败 code=%s" % (tag, code))
            continue
        try:
            r = ET.parse(f).getroot()
        except Exception as e:
            print("%s 解析失败 %s" % (tag, e))
            continue
        progs = {}
        for p in r.findall("programme"):
            progs.setdefault(p.get("channel"), []).append(p)
        for c in r.findall("channel"):
            pubs.append((idx, c.get("id"), c.findtext("display-name") or "", progs.get(c.get("id"), [])))
        print("%s ok channels=%d programmes=%d" % (tag, len(r.findall("channel")), len(r.findall("programme"))))

    out = ET.Element("tv", {"generator-info-name": "public-epg"})
    matched = 0
    for cid, title in ours:
        n = norm(title); key = cctvkey(title); st = strip_tail(title)
        cands = []
        alias = ALIAS.get(title)
        for prio, pcid, pname, pprogs in pubs:
            if not pprogs:
                continue
            pn = norm(pname)
            if alias:
                if pn == norm(alias):
                    cands.append((1, prio, pcid, pname, pprogs))
                continue
            score = None
            if key and cctvkey(pname) == key:
                score = 0
            elif pn == n or pn == st:
                score = 1
            elif key is None and st and (pn.startswith(st) or st.startswith(pn)):
                score = 2
            if score is not None:
                cands.append((score, prio, pcid, pname, pprogs))
        if not cands:
            continue
        cands.sort(key=lambda x: (x[0], x[1]))
        best = cands[0]
        # 合并同名候选（不同源）的节目，按开始时间去重，源优先级高的保留
        chosen = {}
        for score, prio, pcid, pname, pprogs in cands:
            if (score, strip_tail(pname)) != (best[0], strip_tail(best[3])):
                continue
            for p in pprogs:
                k = p.get("start")
                if k not in chosen or prio < chosen[k][0]:
                    chosen[k] = (prio, p)
        el = ET.SubElement(out, "channel", {"id": cid})
        ET.SubElement(el, "display-name").text = title
        for k in sorted(chosen):
            p = chosen[k][1]
            cp = ET.SubElement(out, "programme", {"channel": cid, "start": p.get("start"), "stop": p.get("stop") or p.get("start")})
            t = p.findtext("title")
            ET.SubElement(cp, "title").text = t or ""
        matched += 1

    ET.indent(out)
    with open(OUT, "w", encoding="utf-8") as f:
        f.write('<?xml version="1.0" encoding="UTF-8"?>\n')
        f.write(ET.tostring(out, encoding="unicode") + "\n")
    print("public-epg: matched_channels=%d programmes=%d -> %s" % (matched, len(out.findall("programme")), OUT))

main()
