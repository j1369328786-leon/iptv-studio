# iptv-studio

家庭自建 IPTV 前端：组播转 HTTP、直播页、回看、**时移（复用回看链 + playseek 改写）**。
面向运营商 IPTV 环境（家庭光纤宽带 + 运营商组播 + TVOD 回看鉴权）验证通过，
跑在一台 OpenWrt（或任意 Linux）路由器上，前端是纯静态 HTML + CGI，无后端框架、无数据库。

> **不含任何运营商 IPTV 凭据**，也不含账号专属的频道/通道码清单；
> 文档里的服务器地址、组播段、内网地址均为通用占位，非真实环境值。

## 架构

```
运营商组播 (rtp://<组播组>:<端口>)
        │
        ▼
udpxy / rtp2httpd  ── 4022 端口，ests 单路干净 TS
        │
        ├─► ts-hub.py (4023) 多客户端共享分发 + tsafix 修补
        │        │
        ▼        ▼
   live.html（直播/时移/回看合一）
        │
        ├── 时移 /cgi-bin/shiftrecall?code=&off= → shift_recall.py
        │        取该台一个已播节目 cid → authorize 拿 TVOD rtsp
        │        → 把 URL 的 playseek 改写成 [now-off, now] → 播
        │
        └── 回看 /cgi-bin/recalllast?code=&days= → recall_last.py
                 取最近一档已播完节目，从节目头播
```

时移和回看**共用一条链**（运营商 RTSP + cid + playseek），不再维护独立的 playseek 通道表；
老 `/cgi-bin/shift`（shift_relay.py）仅作为兜底保留。

## 目录

| 路径 | 说明 |
|---|---|
| `www/` | 前端静态页：`live.html`（直播+时移+回看）、`index.html`（直播管理）、`recall.html`（回看页）、`manual.md`（链接手册） |
| `cgi-bin/` | uhttpd CGI：`shift` / `shiftrecall` / `recalllast` / `recall` / `recallctl` / `iptvctl` / `ts` / `shiftnum` / `shiftlist` / `udxstat` / `uictl` / `iptvcheck`（检测源：逐台取流校验） |
| `scripts/` | Python 取流与服务：`shift_recall.py`、`recall_last.py`、`recall_relay.py`、`shift_relay.py`、`recall_ctl.py`、`ts-hub.py`、`tsafix.py`、`iptv_check.sh`（频道校验）、`iptv_tscheck.lua`（TS 校验器）、`iptv-health.py`（rtp2httpd 零探测体检） |
| `config/` | `secret.example.py`（凭据模板）、`config.example.py`（站点常量） |
| `epg/` | 节目单流水线：5 个数据源的抓取/合并/打包脚本 + 静态兜底表，详见 `epg/README.md` |
| `docs/` | 部署与运维说明 |

## 部署要点

1. `www/*` → `/www/iptv/`，`cgi-bin/*` → `/www/cgi-bin/`（`chmod 755`）
2. `scripts/*` → `/usr/bin/`（`chmod 755`）
3. 写 `/etc/iptv_studio/secret.py`（照 `config/secret.example.py` 填）：`USERID` / `DEVTYPE` / `AUTHINFO` 必须换成你自己账号的值；`PLTV_TOKEN` 是运营商公共固定串，模板里已给真值可直接用
4. 频道清单放 `/www/iptv/live-channels.json`、`/etc/iptv_studio/recall_master.json`
5. uhttpd 需允许 CGI 执行；`net.core.rmem_max` 建议 ≥ 8MB

## 已知边界

- 运营商的回看鉴权是**单会话**：机顶盒在播时，外面的 `authorize` 会被拒（400 System error）；连续刷新 token 也会把会话挤掉
- `authorize` 对“今天已播完但刚结束”的节目常返 400，对昨天及更早的节目稳定 200，所以取 cid 要按天多组重试
- 没有节目单的频道（如自建的 CCTV-3/5/6/8）无法回看/时移，只能直播
- 只把“实测能出流”的频道放进回看表，宁缺不假


## 怎么查运营商侧的原始地址

`full.m3u` 里的条目都是本机包装地址（udpxy 转封装 / 自家 CGI），原始地址由 `rawurl` 实时给出：

```sh
curl -s 'http://<路由器IP>/cgi-bin/rawurl?code=<频道码>&off=600'
```

返回三样：

| 字段 | 含义 |
|---|---|
| `live` | `rtp://<组播组>:<端口>` —— 运营商原始组播，未经 udpxy |
| `recall` | `rtsp://<TVOD服务器>/TVOD/<路径>/<smil>?playseek=<起>-<止>&accountinfo=...` —— authorize 原文 |
| `shift` | 同一条 rtsp，只把 `playseek` 改写成 `[now-off, now]` —— 这就是“时移”的全部秘密 |

回看 rtsp 里的 `smil` 名由运营商鉴权接口下发，**不能靠频道号推算**；`accountinfo` 每次鉴权都不同（含时间戳与签名），
所以原始地址只能实时取，写不进静态列表。M3U 里每台下面的 `# 原始组播:` 是能静态算的部分，
时移/回看那两行只给方法与时移的 offset 说明。

`build_m3u.py` 就是生成 `full.m3u` 的脚本，改频道清单后重跑即可。

## 许可

仅供学习与自建环境交流；代码中用到的运营商接口、频道资源不属于本仓库分发的范围，
请自行确认当地运营商条款。请勿用于商业分发。
