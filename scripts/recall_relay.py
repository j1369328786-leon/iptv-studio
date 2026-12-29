#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""IPTV 回看取流转发：向运营商 EPG 申请 RTSP 地址，走 RTSP over TCP(interleaved) 取流，
剥离 RTP 头后把纯 MPEG-TS 写给 stdout（供 CGI 直接输出给播放器）。

用法：recall_relay.py <schedule_code>

鉴权说明（2026-11-23 重写）：运营商已改为 OAuth 发 token，写死的 Authorization 值会失效。
流程为：先 GET /EPG/oauth/v2/token（携带设备 authinfo）拿 access_token 与 JSESSIONID Cookie，
再用该 token + Cookie 调 authorize。token 有效期 7200 秒，本地缓存并在 401 时自动重换。
"""
import json
import socket
import struct
import sys
import time
import os
import subprocess

AUTH_HOST = os.environ.get("AUTH_HOST", "10.1.4.4:33200")
AUTH_PATH = "/EPG/interEpg/user/default/authorize"
CACHE = "/tmp/recall_token.json"

# ---- 私有凭据：真值放 /etc/iptv_studio/secret.py（不入库），见 config/secret.example.py ----
SECRET_FILE = os.environ.get("IPTV_SECRET", "/etc/iptv_studio/secret.py")
_SEC = {}
try:
    if os.path.exists(SECRET_FILE):
        exec(open(SECRET_FILE, encoding="utf-8").read(), _SEC)
except Exception:
    _SEC = {}
USERID = os.environ.get("IPTV_USERID") or _SEC.get("USERID") or ""
DEVTYPE = os.environ.get("IPTV_DEVTYPE") or _SEC.get("DEVTYPE") or "EC6110T_example"
AUTHINFO = os.environ.get("IPTV_AUTHINFO") or _SEC.get("AUTHINFO") or ""
PLTV_TOKEN = os.environ.get("PLTV_TOKEN") or _SEC.get("PLTV_TOKEN") or ""
if not AUTHINFO:
    print("recall_relay: AUTHINFO 未配置（/etc/iptv_studio/secret.py）", file=sys.stderr)

TOKEN_PATH = ("/EPG/oauth/v2/token?grant_type=EncryToken&client_id=android"
              "&UserID=%s&DeviceType=%s&DeviceVersion=1.0.0.1"
              "&authinfo=%s"
              "&tvdesktopid=&SampleId=2&userdomain=null&datadomain=null"
              % (USERID, DEVTYPE, AUTHINFO))
COOKIE = "/tmp/recall_cookie.txt"
REFRESH_AFTER = 0  # 每次播放现场取 token（运营商单会话，新 token 会顶掉旧 token）

IFACE = os.environ.get("IPTV_IFACE", "")  # 可选：指定从哪个 IPTV 端出流（eth2 / eth2b）


def _connect(host, port):
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    if IFACE:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_BINDTODEVICE, IFACE.encode())
    sock.settimeout(10)
    sock.connect((host, port))
    return sock


def _refresh_token():
    """向运营商 OAuth 取新 access_token，并保存会话 Cookie。"""
    try:
        out = subprocess.check_output([
            "curl", "-s", "-c", COOKIE, "-m", "12",
            ] + (["--interface", IFACE] if IFACE else []) + [
            "-H", "User-Agent: okhttp/3.8.0",
            "http://%s%s" % (AUTH_HOST, TOKEN_PATH),
        ], timeout=15)
        data = json.loads(out.decode("utf-8", "ignore"))
        tok = data.get("access_token") or ""
        if not tok:
            return ""
        json.dump({"token": tok, "ts": int(time.time())}, open(CACHE, "w"))
        return tok
    except Exception:
        return ""


def _current_token():
    try:
        c = json.load(open(CACHE))
        if c.get("token") and int(time.time()) - int(c.get("ts", 0)) < REFRESH_AFTER:
            return c["token"]
    except Exception:
        pass
    return _refresh_token()


LOCK = "/tmp/recall.lock"


def _acquire_lock(wait=12.0):
    """取 token 到 authorize 之间必须独占，否则会被别的请求顶掉会话。"""
    t0 = time.time()
    while time.time() - t0 < wait:
        try:
            fd = os.open(LOCK, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            os.write(fd, str(os.getpid()).encode())
            os.close(fd)
            return True
        except FileExistsError:
            try:
                if time.time() - os.stat(LOCK).st_mtime > 20:
                    os.unlink(LOCK)
                    continue
            except Exception:
                pass
            time.sleep(0.08)
    return False


def _release_lock():
    try:
        os.unlink(LOCK)
    except Exception:
        pass


def _authorize_once(cid):
    body = json.dumps({
        "cid": cid, "tid": "-1", "supercid": "-2",
        "playType": "4", "contentType": "300",
        "businessType": "5", "idflag": "1",
    }, separators=(",", ":"))
    url = "http://%s%s" % (AUTH_HOST, AUTH_PATH)
    tok = _refresh_token()
    if not tok:
        return ""
    try:
        out = subprocess.check_output([
            "curl", "-s", "-b", COOKIE, "-m", "10", "-X", "POST",
            ] + (["--interface", IFACE] if IFACE else []) + [
            "-H", "Authorization: " + tok,
            "-H", "Content-Type: application/json; charset=utf-8",
            "-H", "User-Agent: okhttp/3.8.0",
            "-d", body, url,
        ], timeout=12)
        data = json.loads(out.decode("utf-8", "ignore"))
    except Exception:
        return ""
    urls = data.get("urls") or []
    if urls and urls[0].get("playurl"):
        return urls[0]["playurl"]
    return ""


def authorize(cid):
    if not _acquire_lock():
        return ""
    try:
        for _ in range(3):
            u = _authorize_once(cid)
            if u:
                return u
            time.sleep(0.1)
        return ""
    finally:
        _release_lock()


class Rtsp:
    def __init__(self, url):
        host, port, path = self._split(url)
        self.url = url
        self.sock = _connect(host, port)
        self.sock.settimeout(10)
        self.cseq = 0
        self.session = ""

    @staticmethod
    def _split(url):
        # rtsp://10.1.0.110:554/<path>
        rest = url[len("rtsp://"):]
        hostport, _, path = rest.partition("/")
        host, _, port = hostport.partition(":")
        return host, int(port or 554), "/" + path

    def request(self, method, extra=""):
        self.cseq += 1
        msg = "%s %s RTSP/1.0\r\nCSeq: %d\r\nUser-Agent: Kodi/20.0\r\n" % (method, self.url, self.cseq)
        if self.session:
            msg += "Session: %s\r\n" % self.session
        msg += extra + "\r\n"
        self.sock.sendall(msg.encode())
        head = b""
        while b"\r\n\r\n" not in head:
            chunk = self.sock.recv(4096)
            if not chunk:
                break
            head += chunk
        head_part, _, rest = head.partition(b"\r\n\r\n")
        lines = head_part.decode("utf-8", "ignore").split("\r\n")
        headers = {}
        for line in lines[1:]:
            if ":" in line:
                k, _, v = line.partition(":")
                headers[k.strip().lower()] = v.strip()
        if "session" in headers:
            self.session = headers["session"].split(";")[0]
        return lines[0] if lines else "", headers, rest

    def describe(self):
        status, headers, rest = self.request("DESCRIBE", "Accept: application/sdp\r\n")
        if "302" in status and headers.get("location"):
            self.sock.close()
            self.url = headers["location"]
            host, port, path = self._split(self.url)
            self.sock = _connect(host, port)
            self.sock.settimeout(10)
            self.cseq += 1
            status, headers, rest = self.request("DESCRIBE", "Accept: application/sdp\r\n")
        return status

    def setup_play(self, off=0.0):
        self.request("SETUP", "Transport: RTP/AVP/TCP;unicast;interleaved=0-1\r\n")
        return self.request("PLAY", "Range: npt=%.3f-\r\n" % (off if off > 0 else 0.0))


def iter_ts(rtsp, initial_chunk):
    """从 interleaved 数据里剥出 TS 字节流。"""
    buf = bytearray(initial_chunk)
    out = sys.stdout.buffer
    idle = 0
    while True:
        if len(buf) < 4:
            try:
                chunk = rtsp.sock.recv(65536)
            except socket.timeout:
                idle += 1
                if idle > 6:
                    break
                continue
            if not chunk:
                break
            buf += chunk
            continue
        if buf[0] != 0x24:
            # 非法字节，跳过
            del buf[0]
            continue
        length = struct.unpack(">H", bytes(buf[2:4]))[0]
        if len(buf) < 4 + length:
            try:
                chunk = rtsp.sock.recv(65536)
            except socket.timeout:
                idle += 1
                if idle > 6:
                    break
                continue
            if not chunk:
                break
            buf += chunk
            continue
        payload = buf[4:4 + length]
        del buf[:4 + length]
        if len(payload) > 12:
            cc = payload[0] & 0x0F
            off = 12 + 4 * cc
            ts = payload[off:]
            if ts:
                try:
                    out.write(ts)
                    out.flush()
                except (BrokenPipeError, OSError):
                    return
                idle = 0


def main():
    cid = sys.argv[1] if len(sys.argv) > 1 else ""
    try:
        off = float(sys.argv[2]) if len(sys.argv) > 2 else 0.0
    except ValueError:
        off = 0.0
    if not cid.isdigit():
        return
    try:
        url = authorize(cid)
    except Exception:
        return
    if not url:
        return
    try:
        rtsp = Rtsp(url)
        status = rtsp.describe()
        if "200" not in status:
            return
        _, _, leftover = rtsp.setup_play(off)
        iter_ts(rtsp, leftover)
    except Exception as exc:  # noqa
        print("relay error: %s" % exc, file=sys.stderr)


if __name__ == "__main__":
    main()
