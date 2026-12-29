# 凭据模板 —— 复制到 /etc/iptv_studio/secret.py 后按自己的环境填（该文件不入库）
#
# 字段分两类：
#   ① 账号专属（USERID / DEVTYPE / STB_MAC / AUTHINFO）—— 绑在你自己的宽带账号和机顶盒上，
#      下面填的是**占位假值**，字段名一个都不能少，用的时候必须换成你自己的（抓包或运营商下发参数）。
#      抄别人的填进来一定取不到流，因为鉴权按账号+设备走。
#   ② 运营商公共参数（PLTV_TOKEN）—— 是 PLTV 时移/回看 URL 路径里的固定串，全网通用，
#      所以这里**保留真值**，方便你直接拼出可用的时移地址（见 www/manual.md 第三节）。

USERID     = "example-user-0000001"                # 运营商 EPG 登录用的 UserID（账号标识，换成你自己的）
DEVTYPE    = "EC6110T_example"                     # 机顶盒型号/设备类型串，真实形如 EC6110T_xxxxxxxx
STB_MAC    = "00:11:22:33:44:55"                   # 机顶盒 MAC（占位假值）。本仓库代码默认不发该参数；
                                                   # 若你的运营商鉴权校验 MAC，就在这填自己的真实 MAC。
AUTHINFO   = "0123456789abcdef0123456789abcdef"    # OAuth 取 token 的 authinfo，真实值是长十六进制串
PLTV_TOKEN = "wh7f454c46tw2995819673_-1222944756"  # 运营商公共固定串，保留真值

# 取值优先级（代码已实现）：环境变量 > secret.py > 内置默认
#   IPTV_USERID / IPTV_DEVTYPE / IPTV_AUTHINFO / PLTV_TOKEN
# 只写 secret.py、环境变量留空即可。
