#!/usr/bin/env python3
# 抓「重温经典」频道节目单（万维节目单 epg.wwwsta.com/channel/150）
import sys, re, datetime, subprocess
PROXY = 'http://127.0.0.1:7890'
URL = 'https://epg.wwwsta.com/channel/150/?date=%s'
OUT = sys.argv[1] if len(sys.argv) > 1 else '/root/epg/epg_replay.xml'
CID = 'pub-重温经典'
TZ = datetime.timezone(datetime.timedelta(hours=8))
today = datetime.datetime.now(TZ).date()
raw = []
entries = {}
for d in (0, 1):
    ds = (today + datetime.timedelta(days=d)).strftime('%Y-%m-%d')
    f = '/tmp/wwwsta_%s.html' % ds
    code = subprocess.run(['curl', '-sLx', PROXY, '-m', '25', '-o', f, '-w', '%{http_code}', URL % ds],
                          capture_output=True, text=True).stdout.strip()
    if code != '200':
        print('fetch fail', ds, code); continue
    s = open(f, encoding='utf-8', errors='ignore').read()
    for m in re.finditer(r'<td class="t">(\d{2}:\d{2}) - (\d{2}:\d{2})</td>\s*<td>([^<]*)', s):
        st, en, t = m.group(1), m.group(2), m.group(3).strip()
        if not t or st == '24:00':
            continue
        base = datetime.datetime.strptime(ds, '%Y-%m-%d').replace(tzinfo=TZ)
        sh, sm = [int(x) for x in st.split(':')]
        start = base + datetime.timedelta(hours=sh, minutes=sm)
        if en == '24:00':
            stop = base + datetime.timedelta(days=1)
        else:
            eh, em = [int(x) for x in en.split(':')]
            stop = base + datetime.timedelta(hours=eh, minutes=em)
            if stop <= start:
                stop += datetime.timedelta(days=1)
            raw.append((start, stop, t))
GENERIC = {'剧场', '动画片', '电视剧', '电影', '广告', '节目预告', '其他', '重播', '首播'}
def clean(items):
    items = [i for i in items if i[2] not in GENERIC]
    items.sort(key=lambda i: i[0])
    out = []
    last_stop = None
    for st, sp, t in items:
        if last_stop and st.timestamp() < last_stop.timestamp() - 90:
            continue
        out.append((st, sp, t))
        last_stop = sp
    return out

def esc(x):
    return x.replace('&', '&amp;').replace('<', '&lt;').replace('>', '&gt;')
for st, sp, t in clean(raw):
    entries[int(st.timestamp())] = (sp, t)
lines = ['<?xml version="1.0" encoding="UTF-8"?>', '<tv generator-info-name="wwwsta-replay">',
         '  <channel id="%s">' % CID, '    <display-name>重温经典</display-name>', '  </channel>']
for k in sorted(entries):
    stop, t = entries[k]
    s1 = datetime.datetime.fromtimestamp(k, TZ).strftime('%Y%m%d%H%M%S +0800')
    s2 = stop.strftime('%Y%m%d%H%M%S +0800')
    lines.append('  <programme channel="%s" start="%s" stop="%s">' % (CID, s1, s2))
    lines.append('    <title>%s</title>' % esc(t))
    lines.append('  </programme>')
lines.append('</tv>')
open(OUT, 'w', encoding='utf-8').write('\n'.join(lines) + '\n')
print('replay epg: entries=%d -> %s' % (len(entries), OUT))
