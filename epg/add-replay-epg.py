#!/usr/bin/env python3
import sys, xml.etree.ElementTree as ET
final, extra = sys.argv[1], sys.argv[2]
CID = 'pub-重温经典'
t = ET.parse(final); root = t.getroot()
er = ET.parse(extra).getroot()
for p in list(root.findall('programme')):
    if p.get('channel') == CID: root.remove(p)
for c in list(root.findall('channel')):
    if c.get('id') == CID: root.remove(c)
for c in er.findall('channel'): root.append(c)
for p in er.findall('programme'): root.append(p)
t.write(final, encoding='utf-8', xml_declaration=True)
print('add-replay: programmes+%d' % len(er.findall('programme')))
