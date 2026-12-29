#!/usr/bin/env python3
"""TS 层音频修复代理（跑在 66.2 上，对所有客户端生效）

背景：房山等区县台的音频是 AC-3，Chrome/Android 的 MSE 解不了 → 有画面没声音。
      66.2 的 ffmpeg 编译时禁用了 h264 解码/parser，无法重封装整路流，所以：
      - 视频包原样透传（一个字节不动）
      - 音频包丢掉，改为把 AC-3 裸流喂给本机 ffmpeg 编成 AAC，再按原音频 PID 插回去
      - PMT 里音频 stream_type 由 0x06(AC-3私有) 改成 0x0F(AAC)，重算 CRC32
      - ffmpeg 输出的 PTS 用 -itsoffset 对齐到上游首个音频 PTS，与视频同一时间轴

取流：http://<66.2>:4027/udp/<ip>:<port>
"""
import queue
import re
import socket
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

UPSTREAM = ("192.168.66.2", 4022)
FFMPEG = sys.argv[2] if len(sys.argv) > 2 else "/usr/bin/ffmpeg"
LISTEN = ("0.0.0.0", int(sys.argv[1]) if len(sys.argv) > 1 else 4027)
AUDIO_TYPES = {0x81, 0x87, 0x06, 0x04, 0x03}
VIDEO_TYPES = {0x1B, 0x24, 0x02, 0x01}
PID_NULL = 0x1FFF

lock = threading.Lock()


def crc32_mpeg(data):
    crc = 0xFFFFFFFF
    for b in data:
        crc ^= (b << 24)
        for _ in range(8):
            if crc & 0x80000000:
                crc = ((crc << 1) ^ 0x04C11DB7) & 0xFFFFFFFF
            else:
                crc = (crc << 1) & 0xFFFFFFFF
    return crc


class Reader:
    """把 TCP 字节流切成 188 字节 TS 包"""

    def __init__(self, sock):
        self.s = sock
        self.buf = bytearray()
        self.started = False

    def _fill(self):
        try:
            d = self.s.recv(65536)
        except AttributeError:          # pipe/file 对象没有 recv
            d = self.s.read(65536)
        if not d:
            return False
        self.buf += d
        return True

    def packet(self):
        while True:
            if not self.started:
                i = self.buf.find(b"\x47")
                if i < 0:
                    self.buf.clear()
                elif i > 0:
                    del self.buf[:i]
                if len(self.buf) >= 188:
                    self.started = True
                else:
                    if not self._fill():
                        return None
                    continue
            while len(self.buf) < 188:
                if not self._fill():
                    return None
            if self.buf[0] != 0x47:
                self.started = False
                continue
            p = bytes(self.buf[:188])
            del self.buf[:188]
            return p


def pes_header_len(pkt, off):
    """返回 PES 头的总长度（含起始码），不能确定返回 None"""
    d = pkt[off:]
    if len(d) < 9 or d[:3] != b"\x00\x00\x01":
        return None
    return 9 + d[8]


def parse_pmt(pkt):
    """解析 PMT 包：返回 dict(audio=[pid], video=[pid], pcr, sec_off, sec_len)"""
    if not (pkt[1] & 0x40):
        return None
    off = 4
    if pkt[3] & 0x20:
        off += 1 + pkt[4]
    d = pkt[off:]
    if len(d) < 4:
        return None
    ptr = d[0]
    so = off + 1 + ptr
    sec = pkt[so:]
    if len(sec) < 12 or sec[0] != 0x02:
        return None
    ln = ((sec[1] & 0x0F) << 8) | sec[2]
    if 3 + ln > len(sec):
        return None
    pcr = ((sec[8] & 0x1F) << 8) | sec[9]
    pil = ((sec[10] & 0x0F) << 8) | sec[11]
    j = so + 12 + pil
    end = so + 3 + ln - 4
    audio, video, ast = [], [], {}
    while j + 5 <= end:
        st = pkt[j]
        pid = ((pkt[j + 1] & 0x1F) << 8) | pkt[j + 2]
        el = ((pkt[j + 3] & 0x0F) << 8) | pkt[j + 4]
        if st in AUDIO_TYPES:
            audio.append(pid)
            ast[pid] = st
        elif st in VIDEO_TYPES:
            video.append(pid)
        j += 5 + el
    if not audio:
        return None
    return {"audio": audio, "video": video, "pcr": pcr, "so": so, "end": end, "ast": ast}


def rewrite_pmt(pkt, info, audio_pid):
    """把音频 stream_type 改成 0x0F(AAC)，并重算 CRC32、翻转 version"""
    b = bytearray(pkt)
    so, end = info["so"], info["end"]
    j = so + 12
    pil = ((b[so + 10] & 0x0F) << 8) | b[so + 11]
    j += pil
    changed = False
    while j + 5 <= end:
        pid = ((b[j + 1] & 0x1F) << 8) | b[j + 2]
        el = ((b[j + 3] & 0x0F) << 8) | b[j + 4]
        if pid == audio_pid and b[j] != 0x0F:
            b[j] = 0x0F
            changed = True
        j += 5 + el
    if not changed:
        return bytes(b)
    b[so + 5] = (b[so + 5] & 0xC1) | ((b[so + 5] + 2) & 0x3E)   # version_number +1
    crc_end = so + 3 + (((b[so + 1] & 0x0F) << 8) | b[so + 2]) - 4
    c = crc32_mpeg(bytes(b[so:crc_end]))
    b[crc_end:crc_end + 4] = c.to_bytes(4, "big")
    return bytes(b)


def strip_pcr(pkt, new_pid=None):
    """清掉 adaptation 里的 PCR，并可选改写 PID"""
    b = bytearray(pkt)
    if new_pid is not None:
        b[1] = (b[1] & 0xE0) | ((new_pid >> 8) & 0x1F)
        b[2] = new_pid & 0xFF
    if b[3] & 0x20 and b[4] >= 1:
        fl = 5
        if b[fl] & 0x10:
            b[fl] &= ~0x10
            b[fl + 1:fl + 7] = b"\xff" * 6
    return bytes(b)


def audio_pts(pkt, off):
    d = pkt[off:]
    if len(d) < 19 or d[:3] != b"\x00\x00\x01":
        return None
    if d[6] >> 6 != 2:
        return None
    fl = d[7] >> 6
    if fl not in (2, 3):
        return None
    b = d[9:14]                     # byte8 是 PES_header_data_length，PTS 从第 9 字节起
    return (((b[0] >> 1) & 0x07) << 30) | (b[1] << 22) | ((b[2] >> 1) << 15) | (b[3] << 7) | (b[4] >> 1)


def connect_upstream(chan):
    s = socket.create_connection(UPSTREAM, timeout=6)
    s.sendall(("GET /udp/%s HTTP/1.0\r\n\r\n" % chan).encode())
    s.settimeout(15)
    return s


class Session:
    def __init__(self, chan, out):
        self.chan = chan
        self.out = out
        self.closed = False
        self.wlock = threading.Lock()

    def send(self, data):
        with self.wlock:
            if self.closed:
                return
            try:
                self.out.write(data)
            except Exception:
                self.closed = True

    def run(self):
        try:
            up = connect_upstream(self.chan)
        except Exception:
            return
        rd = Reader(up)
        # 1) 先抓到 PMT
        info = None
        cache = []
        t0 = time.time()
        pmt_pid = None
        while time.time() - t0 < 4 and len(cache) < 3000:
            p = rd.packet()
            if p is None:
                break
            cache.append(p)
            pid = ((p[1] & 0x1F) << 8) | p[2]
            if info is None and (pid == 0 or p[1] & 0x40):
                got = parse_pmt(p)
                if got:
                    info = got
                    pmt_pid = pid
            elif info is not None and pid == pmt_pid and (p[1] & 0x40):
                break
        if not info:
            up.close()
            self.send(b"")
            return
        audio_pid = info["audio"][0]
        ast = info["ast"].get(audio_pid, 0x06)
        # 按 PMT 音频 stream_type 选 demuxer：MP2(0x03/0x04)→mp3，EAC3(0x87)→eac3，其余按 AC-3
        if ast in (0x03, 0x04):
            afmt = "mp3"
        elif ast == 0x87:
            afmt = "eac3"
        else:
            afmt = "ac3"
        # 2) 找首个音频 PES PTS 作为时间基准
        base = None
        for p in cache:
            pid = ((p[1] & 0x1F) << 8) | p[2]
            if pid == audio_pid and (p[1] & 0x40):
                off = 4 + (1 + p[4] if p[3] & 0x20 else 0)
                base = audio_pts(p, off)
                if base is not None:
                    break
        base = 0 if base is None else base
        # 3) 起 ffmpeg：输入 AC-3 裸流，输出 AAC 的 TS，时间轴平移到上游音频 PTS
        args = [FFMPEG, "-hide_banner", "-loglevel", "error",
                "-f", afmt, "-itsoffset", "%.6f" % (base / 90000.0), "-i", "pipe:0",
                "-c:a", "aac", "-b:a", "128k", "-ac", "2",
                "-f", "mpegts", "pipe:1"]
        try:
            ff = subprocess.Popen(args, stdin=subprocess.PIPE,
                                  stdout=subprocess.PIPE,
                                  stderr=open("/tmp/tsafix-ff.log", "ab"),
                                  bufsize=0)
        except Exception:
            up.close()
            return

        aq = queue.Queue(maxsize=4000)

        def feeder():
            while True:
                b = aq.get()
                if b is None:
                    break
                try:
                    ff.stdin.write(b)
                except Exception:
                    break
            try:
                ff.stdin.close()
            except Exception:
                pass

        def pump():
            rdr = Reader(ff.stdout)
            while not self.closed:
                p = rdr.packet()
                if p is None:
                    break
                pid = ((p[1] & 0x1F) << 8) | p[2]
                if pid in (0, 0x11, 0x1000, PID_NULL):
                    continue
                self.send(strip_pcr(p, audio_pid))

        th_feeder = threading.Thread(target=feeder, daemon=True)
        th_pump = threading.Thread(target=pump, daemon=True)
        th_feeder.start()

        def handle(p):
            pid = ((p[1] & 0x1F) << 8) | p[2]
            if pid == audio_pid:
                b = self._extract_audio(p)
                if b:
                    try:
                        aq.put(b, timeout=0.3)
                    except Exception:
                        pass
                return
            self._to_client(p, info, audio_pid, pmt_pid)

        try:
            for p in cache:
                handle(p)
            th_pump.start()
            while not self.closed:
                p = rd.packet()
                if p is None:
                    break
                handle(p)
        finally:
            self.closed = True
            try:
                aq.put_nowait(None)
            except Exception:
                pass
            try:
                up.close()
            except Exception:
                pass
            try:
                ff.kill()
            except Exception:
                pass

    def _extract_audio(self, p):
        """从音频 TS 包取出 AC-3 裸数据"""
        off = 4 + (1 + p[4] if p[3] & 0x20 else 0)
        if p[1] & 0x40:                              # PUSI：剥掉 PES 头
            hl = pes_header_len(p, off)
            if hl is None:
                return b""
            return p[off + hl:]
        return p[off:]                               # 续包：整段 payload 都是 AC-3

    def _to_client(self, p, info, audio_pid, pmt_pid):
        pid = ((p[1] & 0x1F) << 8) | p[2]
        if pid == audio_pid:
            return                                   # 原 AC-3 音频丢掉
        if pid == pmt_pid and (p[1] & 0x40):
            self.send(rewrite_pmt(p, info, audio_pid))
            return
        self.send(p)


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.0"

    def log_message(self, *a):
        pass

    def do_GET(self):
        m = re.match(r"^/udp/([0-9a-fA-F:.]+):(\d+)$", self.path.split("?")[0])
        if not m:
            self.send_response(404)
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        chan = "%s:%s" % (m.group(1), m.group(2))
        self.send_response(200)
        self.send_header("Content-Type", "video/mp2t")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Connection", "close")
        self.send_header("Access-Control-Allow-Origin", "*")
        self.end_headers()
        Session(chan, self.wfile).run()


def main():
    srv = ThreadingHTTPServer(LISTEN, Handler)
    srv.daemon_threads = True
    print("tsafix listening on %s:%d" % LISTEN, flush=True)
    srv.serve_forever()


if __name__ == "__main__":
    main()
