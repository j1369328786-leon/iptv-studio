# 节目单（EPG）流水线

运营商 IPTV 环境下，每天凌晨自动从多个源抓节目单，合成一份 XMLTV 给前端用。
主入口是 `refresh-epg.sh`，由 cron 每天 4:20 触发：

```sh
20 4 * * * /root/epg/refresh-epg.sh >/dev/null 2>&1
```

> 下文出现的门户主机、专网段、网关均为**通用占位**，真实值由当地运营商下发，请自行替换。

## 五个数据源与合成顺序

```
① 运营商门户 <门户主机>        fetch-portal-epg.py → epg-from-portal.py
                                 ↓ epg_operator.xml（XMLTV）
② 公开源 51zmt / 112114        public-epg.py
   （经本机代理 127.0.0.1:7890）  ↓ epg_public.xml
                                 ↓ merge-epg.py  运营商优先，公开源补缺口
                                 ↓ epg_step1.xml
③ 本地静态兜底                 epg-fallback.xml（本仓库自带）
                                 ↓ merge-epg.py  → epg_final.xml
④ 112114 按台逐频道查询        epg-aux.py（经 7890）→ epg_aux.xml
                                 ↓ merge-aux-epg.py 只填空档
⑤ epg.wwwsta.com 回看节目单    fetch-replay-epg.py（经 7890）→ epg_replay.xml
                                 ↓ add-replay-epg.py 补已完成档
                                 ↓ epg_final.xml（最终）
                                 ↓ build-epg-pack.py → epg-pack.json（前端 live.html 读这个）
                                 ↓ recall-index.py   → recall-channels.json（回看页/回看表）
```

`refresh-epg.sh` 起点会从 `/www/iptv/live-channels.json` 自动生成 `codes.txt`
（`频道码|台名|频道号|转发地址`，一行一台），这就是各抓取脚本的输入清单。
**这份清单是账号专属数据，不入库**，每次跑脚本自动重建。

## 脚本职责

| 脚本 | 职责 |
|---|---|
| `refresh-epg.sh` | 总调度 + 看门狗；生成 `codes.txt`；把产物发布到 `/www/iptv/` |
| `fetch-portal-epg.py` | 向运营商门户批量拉节目单，落成 `epgblob.txt`（原始大块文本） |
| `epg-from-portal.py` | 把 `epgblob.txt` 解析成标准 XMLTV（`epg_operator.xml`） |
| `public-epg.py` | 拉 `epg.51zmt.top/e.xml` 与 `epg.112114.xyz/pp.xml`，按频道名别名映射成 `epg_public.xml` |
| `epg-aux.py` | 112114 按台逐频道补查（`epg_aux.xml`），专门填主源缺的台 |
| `fetch-replay-epg.py` | 拉 `epg.wwwsta.com/channel/<id>/?date=` 的回看节目单（`epg_replay.xml`） |
| `merge-epg.py` | 通用 XMLTV 合并：前者优先、后者只填空，产 `epg_step1.xml` / `epg_final.xml` |
| `merge-aux-epg.py` | 把 `epg_aux.xml` 的空档补进 `epg_final.xml` |
| `add-replay-epg.py` | 把回看节目单里“已播完”的档补进 `epg_final.xml`（回看要靠它挑节目） |
| `build-epg-pack.py` | 压缩成前端用的 `epg-pack.json`（按频道分组，只留必要字段） |
| `recall-index.py` | 生成 `recall-channels.json`：哪些台有节目单、能进回看/时移表 |
| `epg-fallback.xml` | 本地静态兜底节目单（654 档），0 依赖，运营商和公开源都挂时兜底 |

## 看门狗阈值

两道，任一不达标就**保留上一份线上文件**，绝不发空表：

- `programme` 少于 **2000** → `exit 1`，不覆盖 `/www/iptv/epg.xml`
- 打包后频道数少于 **50** → 不覆盖 `/www/iptv/epg-pack.json`

## 输出

| 落位 | 内容 |
|---|---|
| `/www/iptv/epg.xml` | 完整 XMLTV（约 6 MB），覆盖前先存 `epg.xml.prev` |
| `/www/iptv/epg-pack.json` | 前端 `live.html` 直接读的精简版（约 400 KB） |
| `/www/iptv/recall-channels.json` | 可回看/时移的频道索引 |
| `/var/log/epg-refresh.log` | 每次运行的流水日志（每步都写一行，`start / done programmes=N pack_channels=P`） |

## 部署

```sh
mkdir -p /root/epg && cp epg/*.py epg/*.sh epg/epg-fallback.xml /root/epg/
chmod 755 /root/epg/*.py /root/epg/*.sh
# 公开类源走本机代理，需代理在 127.0.0.1:7890 监听
crontab -e   # 加：20 4 * * * /root/epg/refresh-epg.sh >/dev/null 2>&1
```

手工跑一次验证：`sh /root/epg/refresh-epg.sh && tail -20 /var/log/epg-refresh.log`

## 已知边界

- 区级台（如 <区级台> 301/302）在运营商 schedules 接口、51zmt、112114、wwwsta
  **四个源都查不到**，本以为可以在网上补，实际情况是没有；这几个台保持“暂无节目单”。
  运营商节目单接口对这类 code 在任何日期、任何命名下都返 404，不是解析问题。
- `<运营商专网段>` 路由在脚本开头临时插入（`ip route add ... via <专网网关> dev eth2`），
  这是 IPTV 专网段；路由器重启后由脚本自己补回。
- 公开类源全走本机代理的 7890，因为 epg.112114.xyz / epg.wwwsta.com 对大陆以外 IP 有过拦截记录。
