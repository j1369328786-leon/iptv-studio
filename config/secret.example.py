# 私有凭据模板 —— 复制到 /etc/iptv_studio/secret.py 后填入你自己的真值（该文件不入库）
# 说明：本文件里的值全部是**占位假数据**，字段名一个都不能少，只把值换成你自己的即可。
# 这些参数来自你自己账号下的 IPTV 机顶盒（抓包或运营商下发参数得到）；
# 不同账号、不同运营商、不同机顶盒型号，值都不一样，抄别人的填进去一定取不到流。

USERID     = "example-user-0000001"                # 运营商 EPG 登录用的 UserID（账号标识）
DEVTYPE    = "EC6110T_example"                     # 机顶盒型号/设备类型串，真实形如 EC6110T_xxxxxxxx
STB_MAC    = "00:11:22:33:44:55"                   # 机顶盒 MAC（占位假值）。本仓库代码默认不发该参数；
                                                   # 若你的运营商鉴权校验 MAC，就在这填自己的真实 MAC。
AUTHINFO   = "0123456789abcdef0123456789abcdef"    # OAuth 取 token 的 authinfo，真实值是长十六进制串
PLTV_TOKEN = "exampletoken_0000000000"             # PLTV 时移/回看地址里的固定串，真实形如 <32位hex>_-<10位数字>

# 取值优先级（代码已实现）：环境变量 > secret.py > 内置默认
#   IPTV_USERID / IPTV_DEVTYPE / IPTV_AUTHINFO / PLTV_TOKEN
# 只写 secret.py、环境变量留空即可。
