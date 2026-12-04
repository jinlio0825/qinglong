# Qinglong 签到脚本

59 个站点签到脚本，直接用青龙跑。

## 用法

把 `scripts/` 目录下的 `.py` 文件复制到青龙的 `/ql/data/scripts/`，
每个脚本建一条定时任务。

## 依赖

```bash
pip3 install requests pycryptodome
```

## 环境变量

各脚本需要不同的凭据，见脚本头部的说明注释。

### code 站（直连 YYB 取码）

以下脚本需要微信 code，必须配置：

```
YYB_BASE = http://192.168.x.x:8000
YYB_REF  = 1
```

未配置时脚本直接报错退出。涉及脚本：

voolga, xinchoyin, purcotton, tencentmap, ctrip, chinamacro,
faw_toyota, dongfeng_nissan, gac_toyota, baiwucha, mawuwang,
yeye_bupaocha, haagendazs, auntea_jenny, mi_community, durex,
ambp, taose, yili, myfoodie, qualcomm_fans

### 签名密钥

| 变量 | 脚本 |
|---|---|
| `YILI_SECRET` | yili.py |
| `HUARUNTONG_SECRET` | crv_wx.py |

## 缓存

部分脚本在 `~/Documents/写代码/` 缓存 token。
**换微信号后清空该目录**，否则会读到旧会话。

## 定时建议

错峰执行，避免同一秒集中取码触发限流。相邻任务间隔 3 分钟以上。

## 脚本清单

### 已适配站点（38）

| 脚本 | 站点 |
|---|---|
| banana.py | 香蕉视频 |
| bwtea.py | 霸王茶姬 |
| colorful.py | 七彩虹 |
| crv_999.py | 华润通 999 答题 |
| crv_ole.py | 华润通 Ole |
| crv_wx.py | 华润通微信版 |
| csair.py | 南方航空 |
| dewu.py | 得物森林 |
| didi.py | 滴滴 |
| epic.py | Epic 免费游戏 |
| erke.py | 鸿星尔克 |
| haday.py | 海天美味馆 |
| heilan.py | 海澜之家 |
| iqiyi.py | 爱奇艺 |
| jindian.py | 金典 |
| jlc.py | 嘉立创 |
| kinder.py | 健达福利社 |
| kuka.py | 顾家家居 |
| lenovo.py | 联想 |
| linli.py | 林里 |
| longfor.py | 龙湖天街 |
| ly_tongcheng.py | 同程旅行 |
| maimen.py | 麦当劳 |
| meituan.py | 美团 |
| midea.py | 美的会员 |
| miniso.py | 名创优品 |
| naixue.py | 奈雪的茶 |
| nestle.py | 雀巢 |
| ninebot.py | 九号出行 |
| nissin.py | 日清体验馆 |
| skyland.py | 森空岛 |
| tomato_king.py | 统一茄皇 |
| weread.py | 微信读书 |
| wps_benefits.py | WPS 天天领福利 |
| wps_taskcenter.py | WPS 任务中心 |
| xiaoheihe.py | 小黑盒 |
| xniu.py | 小牛电动 |
| zeekr.py | 极氪 |

### code 站（21）

| 脚本 | 站点 |
|---|---|
| voolga.py | 敷尔佳 |
| xinchoyin.py | 心相印 |
| purcotton.py | 全棉时代 |
| tencentmap.py | 腾讯地图 |
| ctrip.py | 携程 |
| chinamacro.py | 万家乐 |
| faw_toyota.py | 一汽丰田丰享汇 |
| dongfeng_nissan.py | 东风日产人车生活 |
| gac_toyota.py | 广汽丰田新能源 |
| baiwucha.py | 白雾茶 |
| mawuwang.py | 马伍旺饮料厂 |
| yeye_bupaocha.py | 爷爷不泡茶 |
| haagendazs.py | 哈根达斯 |
| auntea_jenny.py | 沪上阿姨 |
| mi_community.py | 小米社区 |
| durex.py | 杜蕾斯 |
| ambp.py | 安慕希 |
| taose.py | 桃色 |
| yili.py | 伊利 |
| myfoodie.py | 麦富迪 |
| qualcomm_fans.py | 骁龙骁友会 |

## 说明

- 所有脚本均为青龙环境编写，可独立运行
- 签到失败不代表脚本有问题，可能是账号未注册或活动已下线
- 部分站点需要先在手机小程序里注册会员才能签到成功
