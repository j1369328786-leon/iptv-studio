# 部署与排错

面向**北京电信** IPTV（组播 `rtp://225.1.x.x`、TVOD 回看 `rtsp://10.1.0.6`、鉴权 `10.1.4.4:33200`）环境整理，路由器侧为 OpenWrt。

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
PLTV_TOKEN = "wh7f454c46tw2995819673_-1222944756"   # 运营商公共固定串，真值可直接用
P
chmod 600 /etc/iptv_studio/secret.py
```

## 三、验证顺序

1. 直播：`curl -s -m 5 'http://<ip>:4022/udp/225.1.0.103:1025' | head -c 20000 | wc -c`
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
- `code` 是运营商频道 24 位长码（也允许 1~4 位短码）
- 只有带 `code` 且运营商有节目单的台，才能回看/时移
