# 部署与排错

面向运营商 IPTV（组播 `rtp://<组播段>:<端口>`、TVOD 回看 `rtsp://<TVOD服务器>`、鉴权 `<鉴权服务器>:<端口>`）环境整理，路由器侧为 OpenWrt。

> 本文出现的所有地址（组播段、TVOD/鉴权/门户服务器、内网前端）均为**通用占位示例**，
> 真实值由当地运营商下发，请按自己环境替换；不同运营商、不同地区通常不通用。

## 一、目录落位

```sh
cp -r www/*         /www/iptv/
cp   cgi-bin/*      /www/cgi-bin/ && chmod 755 /www/cgi-bin/*
cp   scripts/*      /usr/bin/      && chmod 755 /usr/bin/*.py
```

## 二、凭据

```sh
cat > /etc/iptv_studio/secret.py <<'P'
USERID = "..."
AUTHINFO = "..."
PLTV_TOKEN = "<运营商公共串>"   # 运营商侧提供的公共固定串，自己填
P
chmod 600 /etc/iptv_studio/secret.py
```

## 三、验证顺序

1. 直播：`curl -s -m 5 'http://<ip>:4022/udp/<组播组>:<端口>' | head -c 20000 | wc -c`
2. 时移：`curl -s -m 8 'http://<ip>/cgi-bin/shiftrecall?code=<频道码>&off=600' | head -c 60000 | wc -c`
3. 回看：`curl -s -m 8 'http://<ip>/cgi-bin/recalllast?code=<频道码>&days=3' | head -c 60000 | wc -c`
4. 页面：`http://<ip>/iptv/live.html?v=<日期标签>`（带新参数破缓存）

## 四、常见故障

| 现象 | 原因 | 处理 |
|---|---|---|
| `authorize` 返 400 System error | 机顶盒在播抢占单会话 / token 被反复刷新 | 断开机顶盒，等 1 分钟再试 |
| 时移 0 字节 | 该台无节目单 或 授权不许可 | 换台验证，或把该台移出回看表 |
| 回看页空白 | `recallctl?action=list` 未返回 | 检查 `/etc/iptv_studio/recall_master.json` 与 CGI 权限 |
| 直播黑屏但码流正常 | 浏览器不支持该音频编码 | 用 `tsafix.py` 在 TS 层修该频道 |

## 五、数据结构

`recall_master.json` 每项：`{"code","num","title","group","url","live"}`
- `code` 是运营商频道长码（也允许 1~4 位短码）
- 只有带 `code` 且运营商有节目单的台，才能回看/时移

## 六、频道校验（管理页的「检测源」）

`/cgi-bin/iptvcheck?action=run|status` 驱动 `/usr/bin/iptv_check.sh`：逐个频道从
`http://127.0.0.1:4022/udp/<组播组>:<端口>` 取流，交给 `/usr/lib/iptv_tscheck.lua`
判 PAT / PMT / 视频 PES / 加密 / 断续，结果写 `/www/iptv/health.json`：

```json
{"ts":1798835573,"results":{"225.1.0.103:1025":{"ok":1,"bytes":305312,"d":"ok","t":1798835375}}}
```

`t` 是每条结果自己的校验时间，前端据此显示「TS 校验通过｜X 分钟前」；通过有效期 24 小时、
异常 2 小时，超期降级成灰色「待测 / 可疑」而不是继续当红的。

设计取舍（实测得出，不要改回去）：

- **单并发**。`maxclients` 是共享名额，多并发会把正在看直播的客户端挤掉。
- **不要用「读 4KB 就断」做判据**。同一条 TS 流读 4KB 判 `nopat`、读 256KB 才是 `ok`：
  PAT/PMT 的重复间隔决定了它出现得比 4KB 晚。首次读 1MB / 3 秒，失败再重试两次（1.5MB / 6 秒）。
- **单次采样不可靠**。部分台同一个字节数会一次判 `nopat`、一次判 `ok`，所以失败要重试，
  取最好结果；健康台一遍就过，只有异常台才付出重试的时间。
- 一轮 140 台量级约 200 秒。

另有一个零探测的全局体检 `scripts/iptv-health.py`：只读 rtp2httpd 的 `/status/sse` 首帧
（服务版本、客户端数/上限、总带宽、worker 的 `enobufs`/`eagain`/`exhaustions`）加
`/sys/class/net/<上行口>/statistics` 与 `/proc/net/igmp`，判「服务活着 / 上游在流 / 有没有背压」，
不占客户端名额，适合作为健康数据的另一条线索。

安装：

```sh
cp scripts/iptv_check.sh   /usr/bin/ && chmod 755 /usr/bin/iptv_check.sh
cp scripts/iptv-health.py  /usr/bin/ && chmod 755 /usr/bin/iptv-health.py
cp scripts/iptv_tscheck.lua /usr/lib/
cp cgi-bin/iptvcheck       /www/cgi-bin/ && chmod 755 /www/cgi-bin/iptvcheck
```
