# yyb_scripts — 微信小程序签到（YYB 取码 / 抓包 token 注入）

微信小程序类签到脚本，两种认证方式：

1. **YYB 取码**（多数）：脚本 → YYB Go `/wxapp/getCode` → code 换登录态
2. **抓包 token 注入**（服务端走官方 code2session 的站）：YYB code 无效，用面板环境变量注入抓包 token

token 注入型站点与变量：

| 站 | 环境变量 | token 来源 |
|---|---|---|
| 雪花/华润文体荟 | XUEHUA_WEBTOKEN | 小程序抓包 webToken |
| 薇诺娜 | WN_ZG_USER_TOKEN | 小程序抓包 zgUserToken |
| 麦富迪 | MF_MYFOODIE_TOKEN | 小程序抓包 token |
| 沪上阿姨 | HSAY_QM_TOKEN | 小程序抓包 qm-user-token |
| 益禾堂 | YHTEA_QM_TOKEN | 小程序抓包 qm-user-token |
| 富士 instax | INSTAX_TOKEN | 小程序抓包 token |

## 必需环境变量

```
YYB_BASE  = http://<YYB地址>:8000    # YYB 服务地址
YYB_REF   = 1                        # YYB 账号 ID
YYB_TOKEN = <协议令牌>                # YYB 开启鉴权时
```

未配置时脚本直接报错退出。

## 目录结构

```
yyb_scripts/
├── *.py           已整理的脚本，启用前核对活动状态和最新日志
└── pending/       待测或有已知问题，不建议自动启用
```

## 主目录脚本（11 个）

下表不是当前可用性清单：近期已有部分任务因活动结束或登录问题停用。以当前部署日志为准，不要批量实跑验证。

| 脚本 | 站点 | 备注 |
|---|---|---|
| voolga.py | 敷尔佳 | |
| xinchoyin.py | 心相印 | |
| purcotton.py | 全棉时代 | 签到+领水量 |
| tencentmap.py | 腾讯地图 | 金币可提现 |
| ctrip.py | 携程 | |
| chinamacro.py | 万家乐 | 4 项任务 |
| faw_toyota.py | 一汽丰田丰享汇 | |
| dongfeng_nissan.py | 东风日产人车生活 | |
| gac_toyota.py | 广汽丰田新能源 | 需 pycryptodome |
| baiwucha.py | 白雾茶 | 需 pycryptodome |
| mawuwang.py | 马伍旺饮料厂 | 需 pycryptodome |

## pending/ 分类

**⚠️ 有希望复活（需抓包）**

| 脚本 | 站点 | 缺什么 |
|---|---|---|
| yeye_bupaocha.py | 爷爷不泡茶 | `PAOTEA_ACTIVITY_ID`（活动按月轮换） |
| auntea_jenny.py | 沪上阿姨 | `HSAY_BRAND_ID` + `HSAY_ACTIVITY_ID` |
| mi_community.py | 小米社区 | 真机登录一次生成首登票据 |
| myfoodie.py | 麦富迪 | 微信内注册会员 |

**❌ 接口失效（除非重新抓包找到真实接口）**

| 脚本 | 站点 | 根因 |
|---|---|---|
| haagendazs.py | 哈根达斯 | 登录接口是猜的（https 超时 / http 404） |
| durex.py | 杜蕾斯 | 服务器 443/80 全关 |
| ambp.py | 安慕希 | 腾讯 WAF 按 IP 拦截 |
| taose.py | 桃色 | 登录端点不返回 ssid |
| yili.py | 伊利 | 接口 Method Not Exists |
| qualcomm_fans.py | 骁龙骁友会 | 第三方服务下线（502） |
| heytea.py | 喜茶 | 登录接口 401 |
| haidilao.py | 海底捞 | 接口要 openId 不认 code |
| mixue.py | 蜜雪冰城 | 版本闸门 |
| yihetang.py | 益禾堂 | 兑吧混淆方案变更 |
| tastien.py / shuyi.py / juewei.py 等 | 其余 20 站 | 登录接口为推测，实测 401/无效 |

## 缓存

脚本在 `~/Documents/写代码/` 缓存 token。**换微信号后必须清空**：

```bash
rm -f ~/Documents/写代码/*.json
```

## 企迈（qmai）平台注意

爷爷不泡茶、沪上阿姨同属企迈白标平台（webapi.qmai.cn），**签到 activityId 按月轮换**（积分快失效的下月 1 号变化）。即使复活，每月可能需重新抓包更新。
