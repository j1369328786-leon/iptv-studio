#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""IPTV 时移转发：按频道 + 偏移秒数，从 playseek 点顺时间轴往后推，输出纯 MPEG-TS。

用法：shift_relay.py <频道号> <偏移秒数>
频道号对应 /etc/iptv_studio/shift_map.json。
"""
import sys, os, json, time, subprocess, re

SECRET_FILE = os.environ.get("IPTV_SECRET", "/etc/iptv_studio/secret.py")
_SEC = {}
try:
    if os.path.exists(SECRET_FILE):
        exec(open(SECRET_FILE, encoding="utf-8").read(), _SEC)
except Exception:
    _SEC = {}
TOKEN = os.environ.get("PLTV_TOKEN") or _SEC.get("PLTV_TOKEN") or ""   # 私有，见 config/secret.example.py
P = "10000100000000060000000000"
IFACE = os.environ.get("IPTV_IFACE", "br-iptv")
MAP = "/etc/iptv_studio/shift_map.json"
WINDOW_MAX = 7200  # 时移窗口约 2 小时


def fetch(url, t=12):
    return subprocess.check_output(
        ["curl", "-s", "--interface", IFACE, "-m", str(t), url], timeout=t + 3)


def build_url(host, e):
    """拼索引地址：普通台用统一模板，特殊台用表里给定的 smil 目录和参数块。"""
    grp = str(e["grp"])
    code = str(e["code"]).zfill(6)
    fmt = str(e.get("fmt") or "83")
    smil = e.get("smil") or (P + code + "_0.smil")
    q = e.get("q") or ("fmt=ts2hls,%s,01.m3u8,0,8595,0,0" % fmt)
    return "http://%s/%s/PLTV/88888913/224/%s/%s/01.m3u8?%s" % (host, TOKEN, grp, smil, q)


def pick_host(hosts, e, seek):
    """按表里的可用主机列表逐个探测，取第一个能出索引的。"""
    cands = list(hosts or [])
    for h in ("10.1.0.111", "10.1.0.112", "10.1.0.69"):
        if h not in cands:
            cands.append(h)
    for h in cands:
        u = build_url(h, e) + "&playseek=%s-" % seek
        try:
            d = fetch(u, 8)
            if b"#EXTM3U" in d:
                return h
        except Exception:
            pass
    return cands[0] if cands else ""


def main():
    if len(sys.argv) < 3:
        return
    ch, off = sys.argv[1], sys.argv[2]
    try:
        off = max(0, min(WINDOW_MAX, int(float(off))))
    except Exception:
        off = 600
    try:
        m = json.load(open(MAP, encoding="utf-8"))
    except Exception:
        return
    e = m.get(str(ch))
    if not e:
        return
    grp, code, fmt = str(e["grp"]), str(e["code"]).zfill(6), str(e.get("fmt") or "83")
    seek = time.strftime("%Y%m%d%H%M%S", time.localtime(time.time() - off))

    host = pick_host(e.get("hosts") or [e.get("host")], e, seek)
    base = build_url(host, e).rsplit("/01.m3u8?", 1)[0]
    idx_url = build_url(host, e) + "&playseek=%s-" % seek

    out = sys.stdout.buffer
    last_seq = -1
    deadline = time.time() + 3 * 3600
    idle = 0
    while time.time() < deadline:
        try:
            idx = fetch(idx_url, 12).decode("utf-8", "ignore")
        except Exception:
            idle += 1
            if idle > 8:
                return
            time.sleep(1.5)
            continue
        entries = []
        ext = 10.0
        for line in idx.splitlines():
            line = line.strip()
            if line.startswith("#EXTINF:"):
                try:
                    ext = float(line.split(":")[1].split(",")[0])
                except Exception:
                    ext = 10.0
            elif line and not line.startswith("#"):
                mm = re.match(r"(\d+)\.ts", line)
                if not mm:
                    continue
                entries.append((int(mm.group(1)), line, ext))
        if not entries:
            time.sleep(2)
            continue
        progressed = False
        for seq, tsline, dur in entries:
            if seq <= last_seq:
                continue
            t0 = time.time()
            try:
                data = fetch(base + "/" + tsline, 25)
            except Exception:
                break
            if not data:
                break
            try:
                out.write(data)
                out.flush()
            except Exception:
                return
            last_seq = seq
            progressed = True
            idle = 0
            el = time.time() - t0
            if el < dur:
                time.sleep(dur - el)
        if not progressed:
            # 已追到最新片，等下一片生成
            idle += 1
            if idle > 20:
                return
            time.sleep(2)
    return


if __name__ == "__main__":
    try:
        main()
    except (BrokenPipeError, KeyboardInterrupt):
        pass
