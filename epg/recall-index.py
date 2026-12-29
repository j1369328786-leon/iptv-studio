#!/usr/bin/env python3
"""生成回看频道索引 recall-channels.json。

判定依据：运营商门户 /schedules/{code}_{date}.json 里 channel.reviewBtime 非空，
即该频道开通了回看（reviewBtime 列出可回看的具体节目时段）。

数据来源：
  频道清单  -> 66.2:/www/iptv/live-channels.json（含 32 位频道 code）
  门户查询  -> 127.0.0.1:${EPG_TUNNEL_PORT}（refresh-epg.sh 建立的 ssh -L 隧道）

用法：python3 recall-index.py   （隧道需已建立，端口默认 18091）
输出：当前目录 recall-channels.json；一条都没拿到时退出码 1，不下发。
"""
import concurrent.futures as cf
import datetime
import json
import os
import sys
import urllib.request

BASE = "http://127.0.0.1"
CHANNELS = BASE + "/iptv/live-channels.json"
OUT = "recall-channels.json"
PORT = os.environ.get("EPG_TUNNEL_PORT", "18091")
PORTAL = "http://10.1.65.43/schedules/%s_%s.json"
DAYS = [1, 2, 3]  # 往前试 1~3 天，任一天有节目单即视为可回看


def portal(code, ymd):
    req = urllib.request.Request(PORTAL % (code, ymd), headers={"Host": "10.1.65.43"})
    try:
        with urllib.request.urlopen(req, timeout=8) as r:
            return json.loads(r.read().decode("utf-8", "replace"))
    except Exception:
        return None


def probe(ch):
    code = ch.get("id", "")
    if not (len(code) == 32 and code.isdigit()):
        return None
    for cand in (code, "0101" + code[8:]):
        for d in DAYS:
            ymd = (datetime.date.today() - datetime.timedelta(days=d)).strftime("%Y%m%d")
            body = portal(cand, ymd)
            if not isinstance(body, dict):
                continue
            chinfo = body.get("channel") or {}
            review = (chinfo.get("reviewBtime") or "").strip()
            if body.get("schedules") and review:
                return dict(code=cand, num=ch.get("num", ""), title=ch.get("title", ""),
                            group=ch.get("group", ""), url=ch.get("url", ""),
                            reviewBtime=review,
                            timeShiftBtime=(chinfo.get("timeShiftBtime") or "").strip())
            # 该 code 能查到节目单但无回看，换下一个候选
            break
    return None


def main():
    try:
        chans = json.load(urllib.request.urlopen(CHANNELS, timeout=15))
    except Exception as e:
        print("读取频道清单失败: %s" % e, file=sys.stderr)
        sys.exit(1)

    todo = [c for c in chans if len(c.get("id", "")) == 32 and c.get("id", "").isdigit()]
    out = []
    with cf.ThreadPoolExecutor(max_workers=8) as ex:
        for r in ex.map(probe, todo):
            if r:
                out.append(r)

    out.sort(key=lambda x: int(x["num"]) if str(x["num"]).isdigit() else 9999)
    if not out:
        print("回看索引为空（门户未返回 reviewBtime），保留旧文件不下发", file=sys.stderr)
        sys.exit(1)

    with open(OUT, "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=1)
    print("recall channels %d / 可回看探测 %d" % (len(out), len(todo)))


if __name__ == "__main__":
    main()
