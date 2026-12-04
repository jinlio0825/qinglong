# pending — 待测 / 已知问题站

36 个 code 站脚本，当前**不可直接使用**。留档备查，复活后移入上级目录。

## 分级

### ⚠️ 需抓包复活（4 站）— 优先处理

| 脚本 | 站点 | 缺什么 | 配置变量 |
|---|---|---|---|
| yeye_bupaocha.py | 爷爷不泡茶 | 签到 activityId（按月轮换） | `PAOTEA_ACTIVITY_ID` |
| auntea_jenny.py | 沪上阿姨 | brandId + activityId | `HSAY_BRAND_ID` / `HSAY_ACTIVITY_ID` |
| mi_community.py | 小米社区 | 真机首登票据 | 手机打开小米社区小程序登录一次 |
| myfoodie.py | 麦富迪 | 会员注册 | 微信内注册后直接跑 |

### ❌ 接口失效（32 站）— 除非重新抓包

| 脚本 | 站点 | 根因 |
|---|---|---|
| haagendazs.py | 哈根达斯 | 登录接口为猜测：https 443 超时、http 80 存活但路径 404 |
| durex.py | 杜蕾斯 | 服务器 443/80 全关（服务下线） |
| ambp.py | 安慕希 | 腾讯 WAF 按 IP 信誉拦截（换 TLS 指纹无效，需换出口 IP） |
| taose.py | 桃色 | 所有候选登录端点不返回 ssid |
| yili.py | 伊利 | mall 板块 Method Not Exists（jifen 板块正常） |
| qualcomm_fans.py | 骁龙骁友会 | qualcomm.boysup.cn 返回 502 HTML（服务下线） |
| heytea.py | 喜茶 | 401 Unauthorized |
| haidilao.py | 海底捞 | 301001「第三方登录用户ID不能为空」（要 openId，不认 code） |
| tastien.py | 塔斯汀 | 401「登录已过期」 |
| mixue.py | 蜜雪冰城 | 「请升级至最新版本」版本闸门 |
| yihetang.py | 益禾堂 | 兑吧改混淆方案（50 组随机 key），固定 key 失效 |
| dominos.py | 达美乐 | 取码成功但后续流程未通 |
| hisense.py | 海信 | 取码成功但后续流程未通 |
| shuyi.py | 书亦烧仙草 | 登录失败（接口推测） |
| junpinhui.py | 君品荟 | 登录失败 + 依赖作者内网 wx_server（未配置 `WX_SERVER_URL` 不可跑） |
| gujing.py | 古井贡酒 | 登录失败 |
| jissbon.py | 杰士邦安心 | 登录失败 |
| bosideng.py | 波司登 | 登录失败 |
| xtep.py | 特步 | 登录失败 |
| midea_home.py | 美的美居 | 登录失败 |
| winona.py | 薇诺娜 | 登录失败 |
| guyu.py | 谷雨 | 登录失败 |
| decathlon.py | 迪卡侬 | 登录失败 |
| changhong.py | 长虹美菱 | 登录失败 |
| snowbeer.py | 雪花 | 接口变更 |
| pangge.py | 胖哥俩 | 接口变更 |
| juewei.py | 绝味鸭脖 | 登录响应空体 |
| oppo.py | OPPO 商城 | 无原脚本，占位 |
| crland_ticket.py | 华润壹票达 | 无原脚本，占位 |
| instax.py | 富士 instax | 无原脚本，占位 |
| crland_sports.py | 华润通文体未来荟 | 登录失败 |
| mobil.py | 美孚臻享俱乐部 | 登录失败 |

## 共性背景

「登录失败」的站大多源于：上游作者把**需要 openId 的登录接口**改造成了
传 code，服务端不认。修复需重新抓包拿到真实的 code 登录接口
（如果品牌根本没开放 code 登录，则无法修复）。

## 通用环境变量

```
YYB_BASE / YYB_REF / YYB_TOKEN   # 取码必需
WX_SERVER_URL                    # 仅 junpinhui.py 需要
```
