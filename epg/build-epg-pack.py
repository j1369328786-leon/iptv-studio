import xml.etree.ElementTree as ET, json, datetime, sys, os

src = sys.argv[1] if len(sys.argv) > 1 else '/tmp/epg_final.xml'
out = sys.argv[2] if len(sys.argv) > 2 else 'epg-pack.json'

tz = datetime.timezone(datetime.timedelta(hours=8))


def parse(t):
    # 'YYYYMMDDHHMMSS +0800'
    t = t.strip()
    d = t.split()[0]
    dt = datetime.datetime.strptime(d[:14], '%Y%m%d%H%M%S').replace(tzinfo=tz)
    return int(dt.timestamp())


now = int(datetime.datetime.now(tz).timestamp())
lo = now - 6 * 3600          # 保留 6 小时前，长节目也能显示
hi = now + 36 * 3600         # 未来 36 小时

pack = {}
cur_id = None
for ev, el in ET.iterparse(src, events=('start', 'end')):
    if ev == 'start' and el.tag == 'programme':
        cur_id = el.get('channel')
    elif ev == 'end' and el.tag == 'programme':
        try:
            s = parse(el.get('start'))
            e = parse(el.get('stop'))
        except Exception:
            el.clear(); continue
        if e >= lo and s <= hi:
            title = el.findtext('title') or ''
            pack.setdefault(cur_id, []).append([s, e, title.strip()])
        el.clear()

for k in pack:
    pack[k].sort(key=lambda r: r[0])

json.dump(pack, open(out, 'w', encoding='utf-8'), ensure_ascii=False, separators=(',', ':'))
print('channels', len(pack), 'programmes', sum(len(v) for v in pack.values()),
      'bytes', os.path.getsize(out))
