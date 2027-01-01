
#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""IPTV 链路健康快照（只读、零探测）。

设计取舍
--------
本机的源是自建 rtp2httpd（电信组播 → HTTP 单播），不是第三方公开源。
所以不做「逐条 URL 体检」那一套：141 条并发探测会占满 maxclients 名额，
而且答不对问题——自建源的失效是整组同时死，不是逐个随机死。

真正的健康信号有两处，都是白拿的：
  1) rtp2httpd 自己的 /status/sse 首帧：版本、客户端数/上限、总带宽、
     每个 worker 的 enobufs/eagain 与连接池 exhaustions（背压指标）
  2) 内核计数器：br-iptv 的组播收包增量、/proc/net/igmp 的加入组数

抽样播放验证（--probe）只在需要时手动触发：一次只拉 1 条，读到 4KB 立即断开。

用法
----
  iptv-health.py                # 快照 + 判定，写 JSON 与日志
  iptv-health.py --json         # 只打印 JSON
  iptv-health.py --probe        # 额外做一次抽样播放（4KB 即断）
  iptv-health.py --probe-url URL
"""
import json
import os
import re
import sys
import time
import urllib.request
import urllib.error

SSE_URL = "http://127.0.0.1:4022/status/sse"
OUT_JSON = "/root/iptv-health.json"
LOG = "/root/iptv-health.log"
KEEP = 500
IFACE = "br-iptv"
SYS = "/sys/class/net/%s/statistics" % IFACE
DEFAULT_PROBE = "http://127.0.0.1:4022/udp/225.1.0.103:1025"
PROBE_BYTES = 4096          # 借用 tvbox-desktop 的做法：够看清头就断，绝不拉整条流
PROBE_SEC = 6


def sse_snapshot(timeout=3):
    """读 SSE 的第一帧 data: 就断开。不占用任何客户端名额。"""
    req = urllib.request.Request(
        SSE_URL, headers={"Accept": "text/event-stream", "Cache-Control": "no-cache"}
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        for raw in resp:
            line = raw.decode("utf-8", "replace").strip()
            if line.startswith("data:"):
                return json.loads(line[5:].strip())
    raise RuntimeError("SSE 未给出首帧")


def read_int(path):
    try:
        with open(path) as f:
            return int(f.read().strip())
    except Exception:
        return None


def mcast_delta(sec=2):
    """组播收包增量：上游活着就会涨；客户端在放却不涨 = 上游死了。"""
    p0 = read_int(SYS + "/multicast")
    b0 = read_int(SYS + "/rx_bytes")
    time.sleep(sec)
    p1 = read_int(SYS + "/multicast")
    b1 = read_int(SYS + "/rx_bytes")
    dp = (p1 - p0) if (p0 is not None and p1 is not None) else None
    db = (b1 - b0) if (b0 is not None and b1 is not None) else None
    return dp, db


def igmp_groups():
    """统计 br-iptv 上已加入的组播组个数。"""
    try:
        with open("/proc/net/igmp") as f:
            lines = f.read().splitlines()
    except Exception:
        return None
    cur = None
    n = 0
    for line in lines:
        if not line.strip():
            continue
        if not line[0].isspace():
            parts = line.split()
            cur = parts[1] if len(parts) > 1 else None
            continue
        if cur == IFACE and re.match(r"^[0-9A-Fa-f]{8}\s", line.strip()):
            n += 1
    return n


def probe_one(url, budget=PROBE_BYTES, timeout=PROBE_SEC):
    """抽样：只读到 budget 字节就断，返回 (ok, 字节数, content-type, 耗时ms, 原因)。"""
    t0 = time.time()
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "iptv-health/1.0"})
        with urllib.request.urlopen(req, timeout=timeout) as r:
            ctype = r.headers.get("Content-Type", "")
            got = r.read(budget)
            ms = int((time.time() - t0) * 1000)
            if not got:
                return False, 0, ctype, ms, "读到 0 字节"
            if "video/mp2t" in ctype or "octet-stream" in ctype:
                return True, len(got), ctype, ms, ""
            return False, len(got), ctype, ms, "返回不是 TS 流（%s）" % (ctype or "无 content-type")
    except urllib.error.HTTPError as e:
        return False, 0, "", int((time.time() - t0) * 1000), "HTTP %s" % e.code
    except Exception as e:
        return False, 0, "", int((time.time() - t0) * 1000), str(e)[:80]


def main():
    want_json = "--json" in sys.argv
    do_probe = "--probe" in sys.argv
    probe_url = DEFAULT_PROBE
    if "--probe-url" in sys.argv:
        i = sys.argv.index("--probe-url")
        if i + 1 < len(sys.argv):
            probe_url = sys.argv[i + 1]

    snap = None
    err = None
    try:
        snap = sse_snapshot()
    except Exception as e:
        err = str(e)[:120]

    dp, db = mcast_delta(2)
    groups = igmp_groups()

    verdict, reason = "OK", ""
    svc = {}
    workers = []

    if snap is None:
        verdict, reason = "FAIL", "rtp2httpd 状态接口不可用：%s" % err
    else:
        total_clients = snap.get("totalClients", 0)
        max_clients = snap.get("maxClients", 0)
        bw = snap.get("totalBandwidth", 0)
        up_h = round(snap.get("uptimeMs", 0) / 3600000.0, 1)
        svc = {
            "version": snap.get("version"),
            "uptime_h": up_h,
            "clients": total_clients,
            "max_clients": max_clients,
            "bandwidth_bps": bw,
            "bytes_sent": snap.get("totalBytesSent"),
        }
        for w in snap.get("workers", []) or []:
            workers.append({
                "id": w.get("id"),
                "pid": w.get("pid"),
                "clients": w.get("activeClients"),
                "bandwidth": w.get("totalBandwidth"),
                "enobufs": (w.get("send") or {}).get("enobufs"),
                "eagain": (w.get("send") or {}).get("eagain"),
                "exhaustions": (w.get("pool") or {}).get("exhaustions"),
                "utilization": (w.get("pool") or {}).get("utilization"),
            })

        # enobufs / eagain / exhaustions 都是累计值，只有「比上次快照涨了」才算异常。
        # 首次运行（没有上次状态）不告警，只记基线。
        prev = {}
        try:
            with open(OUT_JSON) as f:
                for w in (json.load(f) or {}).get("workers", []) or []:
                    prev[w.get("id")] = w
        except Exception:
            prev = {}
        for w in workers:
            p = prev.get(w.get("id"))
            for key in ("enobufs", "eagain", "exhaustions"):
                cur, old = w.get(key), (p or {}).get(key)
                if cur is None:
                    continue
                w[key + "_delta"] = (cur - old) if (old is not None and cur >= old) else 0

        # 判定顺序：先服务，再上游，最后背压
        if total_clients >= max_clients:
            verdict, reason = "WARN", "客户端已占满 %d/%d" % (total_clients, max_clients)
        elif total_clients > 0 and dp == 0:
            verdict, reason = "WARN", "有 %d 个客户端在放，但 2 秒内组播收包增量为 0（上游可能断）" % total_clients
        elif total_clients > 0 and bw == 0:
            verdict, reason = "WARN", "有客户端但总带宽为 0"
        for w in workers:
            if w.get("exhaustions_delta"):
                verdict = "WARN"
                reason = (reason + "; " if reason else "") + "worker%d 连接池耗尽 +%s 次" % (w.get("id"), w.get("exhaustions_delta"))
            if w.get("enobufs_delta"):
                verdict = "WARN"
                reason = (reason + "; " if reason else "") + "worker%d enobufs +%s（发送缓冲不足）" % (w.get("id"), w.get("enobufs_delta"))

    result = {
        "at": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "verdict": verdict,
        "reason": reason,
        "service": svc,
        "workers": workers,
        "upstream": {
            "iface": IFACE,
            "mcast_delta_2s": dp,
            "rx_bytes_delta_2s": db,
            "igmp_groups": groups,
        },
    }

    if do_probe:
        ok, nbytes, ctype, ms, why = probe_one(probe_url)
        result["probe"] = {
            "url": probe_url, "ok": ok, "bytes": nbytes,
            "content_type": ctype, "ms": ms, "error": why,
        }
        if not ok and verdict == "OK":
            result["verdict"] = "WARN"
            result["reason"] = "抽样播放失败：%s" % why

    if want_json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0

    try:
        with open(OUT_JSON, "w") as f:
            json.dump(result, f, ensure_ascii=False)
    except Exception:
        pass

    line = "%s %-4s %s | 服务 %s up=%sh 客户端 %s/%s 带宽 %s | 组播+%s 组%s%s" % (
        result["at"], result["verdict"], (("[" + result["reason"] + "] ") if result["reason"] else ""),
        (svc.get("version") or "-"), (svc.get("uptime_h") or "-"),
        svc.get("clients", "-"), svc.get("max_clients", "-"), svc.get("bandwidth_bps", "-"),
        dp if dp is not None else "?", groups if groups is not None else "?",
        (" | probe=" + ("ok(%sms)" % result["probe"]["ms"] if result.get("probe", {}).get("ok") else result.get("probe", {}).get("error"))) if do_probe else "",
    )
    print(line)
    try:
        with open(LOG, "a") as f:
            f.write(line + "\n")
        if os.path.getsize(LOG) > 200000:
            with open(LOG) as f:
                tail = f.readlines()[-KEEP:]
            with open(LOG, "w") as f:
                f.writelines(tail)
    except Exception:
        pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
