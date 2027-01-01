# 凭据模板 —— 复制到 /etc/iptv_studio/secret.py 后按自己的环境填（该文件不入库）
#
# 下面全部是**占位假值**，字段名一个都不能少，用的时候必须换成你自己的
# （抓包或运营商下发参数）。抄别人的填进来一定取不到流，因为鉴权按账号+设备走。

USERID     = "example-user-0000001"                # 运营商 EPG 登录用的 UserID（账号标识，换成你自己的）
DEVTYPE    = "EC6110T_example"                     # 机顶盒型号/设备类型串，真实形如 EC6110T_xxxxxxxx
STB_MAC    = "00:11:22:33:44:55"                   # 机顶盒 MAC（占位假值）。本仓库代码默认不发该参数；
                                                   # 若你的运营商鉴权校验 MAC，就在这填自己的真实 MAC。
AUTHINFO   = "0123456789abcdef0123456789abcdef"    # OAuth 取 token 的 authinfo，真实值是长十六进制串
PLTV_TOKEN = "<运营商公共串>"                       # 运营商侧提供的公共固定串，由运营商文档/抓包得到，自己填

# 取值优先级（代码已实现）：环境变量 > secret.py > 内置默认
#   IPTV_USERID / IPTV_DEVTYPE / IPTV_AUTHINFO / PLTV_TOKEN
# 只写 secret.py、环境变量留空即可。
