#!/usr/bin/env python3
"""同频道多客户端共享一路上游的 TS 分发器（OpenWrt / ImmortalWrt 用）

设计要点：
- 监听 127.0.0.1:4023，只给本机 CGI 用，不对外开端口。
- 每个频道（mcast:mport）只起 一个 curl 上游（指向本机 udpxy 4022）。
- 所有该频道的客户端共享同一份数据块队列；慢客户端丢旧块，不阻塞上游。
- 最后一个客户端断开后，空闲 IDLE_TIMEOUT 秒关掉上游，避免常驻占用组播带宽。

取流：http://127.0.0.1:4023/udp/225.1.0.103:1025
状态：http://127.0.0.1:4023/status
"""
import json
import queue
import re
import signal
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

UPSTREAM = "http://127.0.0.1:4022/udp/{chan}"
LISTEN = ("127.0.0.1", 4023)
IDLE_TIMEOUT = 8.0
QUEUE_MAX = 64
CHUNK = 4096

lock = threading.Lock()
channels = {}


class Channel:
    def __init__(self, chan):
        self.chan = chan
        self.clients = []
        self.proc = None
        self.closed = False
        self.last_active = time.time()
        self.started = time.time()

    def start(self):
        threading.Thread(target=self._reader, daemon=True).start()

    def _reader(self):
        cmd = ["curl", "-s", "--no-buffer", UPSTREAM.format(chan=self.chan)]
        try:
            self.proc = subprocess.Popen(
                cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, bufsize=0
            )
        except Exception:
            self.close()
            return
        out = self.proc.stdout
        while not self.closed:
            data = out.read(CHUNK)
            if not data:
                break
            with lock:
                clients = list(self.clients)
            for q in clients:
                try:
                    q.put_nowait(data)
                except queue.Full:
                    try:
                        q.get_nowait()
                    except Exception:
                        pass
                    try:
                        q.put_nowait(data)
                    except Exception:
                        pass
                except Exception:
                    pass
        self.close()

    def add(self, q):
        with lock:
            self.clients.append(q)
            self.last_active = time.time()

    def remove(self, q):
        with lock:
            if q in self.clients:
                self.clients.remove(q)
            self.last_active = time.time()

    def close(self):
        with lock:
            if self.closed:
                return
            self.closed = True
            self.clients.clear()
            if channels.get(self.chan) is self:
                channels.pop(self.chan, None)
        if self.proc:
            try:
                self.proc.kill()
            except Exception:
                pass


def gc_loop():
    while True:
        time.sleep(2)
        now = time.time()
        with lock:
            dead = [
                ch for ch in channels.values()
                if not ch.clients and now - ch.last_active > IDLE_TIMEOUT
            ]
        for ch in dead:
            ch.close()


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.0"

    def log_message(self, *args):
        pass

    def _plain(self, code, body, ctype="text/plain; charset=utf-8"):
        data = body.encode() if isinstance(body, str) else body
        try:
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Connection", "close")
            self.end_headers()
            self.wfile.write(data)
        except Exception:
            pass

    def do_GET(self):
        path = self.path.split("?")[0]
        if path == "/status":
            with lock:
                snap = {
                    "channels": {
                        ch.chan: {
                            "clients": len(ch.clients),
                            "upstream": bool(ch.proc and ch.proc.poll() is None),
                        }
                        for ch in channels.values()
                    }
                }
            self._plain(200, json.dumps(snap), "application/json")
            return

        m = re.match(r"^/udp/([0-9a-fA-F:.]+):(\d+)$", path)
        if not m:
            self._plain(404, "not found")
            return
        chan = "%s:%s" % (m.group(1), m.group(2))

        q = queue.Queue(maxsize=QUEUE_MAX)
        with lock:
            ch = channels.get(chan)
            if ch is None or ch.closed:
                ch = Channel(chan)
                channels[chan] = ch
                ch.start()
        ch.add(q)

        try:
            self.send_response(200)
            self.send_header("Content-Type", "video/mp2t")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Connection", "close")
            self.end_headers()
            while True:
                data = q.get(timeout=30)
                self.wfile.write(data)
        except Exception:
            pass
        finally:
            ch.remove(q)


def main():
    threading.Thread(target=gc_loop, daemon=True).start()
    srv = ThreadingHTTPServer(LISTEN, Handler)
    srv.daemon_threads = True

    def stop(*_):
        srv.shutdown()

    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)
    srv.serve_forever()


if __name__ == "__main__":
    main()
