# 不需 code 服务的待适配清单

> **数据源**：`服务/registry/sites.yaml`　**生成**：`python 服务/sites/gen_todo.py`
> 完成适配并更新注册表后，重跑本脚本即可刷新标注，无需手工维护。

## 进度

| 项 | 数量 |
|---|---:|
| 不需 code 总数 | 46 |
| ✅ 已完成 | 45 |
| ⬜ 待办 | 1 |
| 需 code（另计，来源未解决） | 47 |

## ⬜ 待办（1 站）

按难度升序。难度越低越容易落地。

| # | 状态 | 站点 | 分类 | 难度 | 凭据 | 源脚本 |
|---:|---|---|---|---:|---|---|
| 1 | ⬜ | 领克 | B 出行 | 3 | Token | `lynkco_daily_tasks.py` |

## ✅ 已完成（45 站）

| # | 状态 | 站点 | 分类 | 难度 | 凭据 | 脚本 |
|---:|---|---|---|---:|---|---|
| 1 | ✅ | 极氪 | B 出行 | 1 | Token | `服务/sites/zeekr.py` |
| 2 | ✅ | 滴滴 | B 出行 | 1 | Token | `服务/sites/didi.py` |
| 3 | ✅ | 美团 | B 出行 | 1 | Token | `服务/sites/meituan.py` |
| 4 | ✅ | WPS天天领福利 | C 网盘 | 1 | Token | `服务/sites/wps_benefits.py` |
| 5 | ✅ | 微信读书 | C 网盘 | 1 | Token/Cookie | `服务/sites/weread.py` |
| 6 | ✅ | 奈雪的茶 | D 茶饮 | 1 | Token | `服务/sites/naixue.py` |
| 7 | ✅ | 霸王茶姬 | D 茶饮 | 1 | AppID | `服务/sites/bwtea.py` |
| 8 | ✅ | 麦当劳 | D 茶饮 | 1 | Token | `服务/sites/maimen.py` |
| 9 | ✅ | 吾爱破解 | E 论坛 | 1 | Cookie | `52破解签到.py` |
| 10 | ✅ | vx健达福利社 | F 品牌 | 1 | Token | `服务/sites/kinder.py` |
| 11 | ✅ | vx日清体验馆 | F 品牌 | 1 | Token | `服务/sites/nissin.py` |
| 12 | ✅ | vx海天美味馆 | F 品牌 | 1 | Token | `服务/sites/haday.py` |
| 13 | ✅ | 华润通999答题 | F 品牌 | 1 | Token | `服务/sites/crv_999.py` |
| 14 | ✅ | 华润通Ole | F 品牌 | 1 | Token | `服务/sites/crv_ole.py` |
| 15 | ✅ | 华润通微信版 | F 品牌 | 1 | Token | `服务/sites/crv_wx.py` |
| 16 | ✅ | 嘉立创 | F 品牌 | 1 | Token | `服务/sites/jlc.py` |
| 17 | ✅ | 得物森林 | F 品牌 | 1 | Token | `服务/sites/dewu.py` |
| 18 | ✅ | 美的会员 | F 品牌 | 1 | Cookie | `服务/sites/midea.py` |
| 19 | ✅ | 金典 | F 品牌 | 1 | Token | `服务/sites/jindian.py` |
| 20 | ✅ | 雀巢 | F 品牌 | 1 | Token | `服务/sites/nestle.py` |
| 21 | ✅ | 顾家家居 | F 品牌 | 1 | AppID | `服务/sites/kuka.py` |
| 22 | ✅ | Epic免费游戏 | G 情报 | 1 | 无 | `服务/sites/epic.py` |
| 23 | ✅ | 九号出行 | H 其他 | 1 | 无 | `服务/sites/ninebot.py` |
| 24 | ✅ | 南方航空 | B 出行 | 2 | Token | `服务/sites/csair.py` |
| 25 | ✅ | 同程旅行 | B 出行 | 2 | Token | `服务/sites/ly_tongcheng.py` |
| 26 | ✅ | 爱奇艺 | C 网盘 | 2 | Cookie | `服务/sites/iqiyi.py` |
| 27 | ✅ | 香蕉视频 | C 网盘 | 2 | 扫码 | `服务/sites/banana.py` |
| 28 | ✅ | 小黑盒 | F 品牌 | 2 | 扫码 | `服务/sites/xiaoheihe.py` |
| 29 | ✅ | 森空岛 | F 品牌 | 2 | Token | `服务/sites/skyland.py` |
| 30 | ✅ | 海澜之家 | F 品牌 | 2 | 客户端凭据 | `服务/sites/heilan.py` |
| 31 | ✅ | 统一茄皇的家-第五期 | F 品牌 | 2 | Token | `服务/sites/tomato_king.py` |
| 32 | ✅ | 龙湖天街 | F 品牌 | 2 | Token | `服务/sites/longfor.py` |
| 33 | ✅ | 七彩虹 | H 其他 | 2 | Token | `服务/sites/colorful.py` |
| 34 | ✅ | 小牛电动 | B 出行 | 3 | 账号密码 | `服务/sites/xniu.py` |
| 35 | ✅ | 林里 | D 茶饮 | 3 | Token | `服务/sites/linli.py` |
| 36 | ✅ | 中国电信 | F 品牌 | 3 | 账号密码 | `电信全任务.py` |
| 37 | ✅ | 名创优品 | F 品牌 | 3 | Token | `服务/sites/miniso.py` |
| 38 | ✅ | WPS任务中心 | C 网盘 | 4 | 客户端凭据 | `服务/sites/wps_taskcenter.py` |
| 39 | ✅ | 夸克网盘 | C 网盘 | 4 | Cookie | `checkIn_Quark.py` |
| 40 | ✅ | 联想 | H 其他 | 4 | 客户端凭据 | `服务/sites/lenovo.py` |
| 41 | ✅ | 鸿星尔克 | H 其他 | 4 | 客户端凭据 | `服务/sites/erke.py` |
| 42 | ✅ | 顺丰速运 | B 出行 | 5 | Token | `sfsy.py` |
| 43 | ✅ | 移动云盘 | C 网盘 | 5 | Token | `移动全任务.py` |
| 44 | ✅ | 中国联通 | F 品牌 | 5 | 账号密码 | `联通全套任务本.py` |
| 45 | ✅ | 什么值得买 | G 情报 | 5 | Token/Cookie | `SMZDM_checkin.py` |

## 待办难度分布

| 难度 | 数量 | 说明 |
|---:|---:|---|
| 3 | 1 | 需签名/加密或扫码 |
