# scripts — 普通站点（Cookie / Token / 账密）

本目录收录 45 个不依赖微信小程序 code 的脚本。配置和运行前提以各脚本说明为准；收录不代表当前活动可用或已完成实测。

## 通用依赖

```bash
pip3 install requests pycryptodome curl_cffi
```

## 通用推送（可选）

```
PLUSPLUS_TOKEN = <PushPlus token>
QYWX_TOKEN     = <企业微信机器人 key>
```

## 各站凭据

凭据获取方式见各脚本头部注释。主要站点：

| 脚本 | 站点 | 凭据类型 | 备注 |
|---|---|---|---|
| china_telecom.py | 中国电信 | token | `.ai/params.md` 有获取方法 |
| china_unicom.py | 中国联通 | cookie | cookie 约 30 天有效 |
| china_mobile.py | 移动云盘 | token | |
| sfsy.py | 顺丰速运 | token | |
| checkIn_Quark.py | 夸克网盘 | cookie | 金币任务部分需人工（baxia 风控） |
| SMZDM_checkin.py | 什么值得买 | cookie | |
| pojie52.py | 吾爱破解 | cookie | |
| nodeseek 系列 | NodeSeek | cookie | Turnstile 登录需 patchright 续期 |
| meituan.py | 美团 | — | 6 项活动 |
| didi.py | 滴滴 | — | 15 项活动 |
| wps_benefits.py / wps_taskcenter.py | WPS | — | 福利+任务中心 |
| weread.py | 微信读书 | — | |
| iqiyi.py | 爱奇艺 | cookie | |
| epic.py | Epic | — | 免费游戏领取 |
| skyland.py | 森空岛 | token | |
| dewu.py | 得物 | — | |
| xiaoheihe.py | 小黑盒 | cookie | |

其余站点均为品牌会员小程序（奶茶/零售/家电等），账号在对应 App/小程序内注册。

## 特殊凭据

| 变量 | 脚本 | 说明 |
|---|---|---|
| `HUARUNTONG_SECRET` | crv_wx.py | 华润通接口签名密钥（抓包获取） |

## 定时建议

- 各站错峰，间隔 ≥1 分钟
- cookie 型站点（联通/SMZDM/52破解等）留意有效期，失效需重新抓

## 与 code_scripts 的区别

本目录所有脚本**不需要微信 code**：凭据直接来自抓包或账密，
可完全脱离微信环境在青龙跑。code_scripts/ 则依赖 YYB 取码服务。

## 其他子目录

- `pending/` 待适配清单
- `monitoring/` 监控推送类
- `other_platforms/` 非青龙平台脚本


## 扩充站（2026-12-10 并入，凭据需抓包）

| 脚本 | 站点 | 环境变量 | 凭据获取 |
|---|---|---|---|
| oppo_store_daily.js | OPPO商城 | oppo_ck | 取CK工具短信 / App抓包，约30天 |
| yili_daily.js | 伊利 | yili_ck | PC微信小程序抓 access-token，约5天 |
| longhu_signin.js + longhu_dxrisk.js | 龙湖天街 | longhu_token | 取Token工具短信 / 抓包，30天滑动续期 |
| maimen_signin.js | 麦当劳麦门 | MAIMEN_TOKEN | 抓包 |
| csair_signin.js | 南方航空 | CSAIR_CK | App抓包 |
| miniso_signin.js | 名创优品 | MINISO_CK | 小程序抓包 |
| rqtyg.js | 日清体验馆 | rqtyg | 小程序抓包 token |
| qchyjlb.js | 雀巢 | qchyjlb | 小程序抓包 Authorization |
| keep.js | Keep | Keep | App抓包 Authorization |
| gjjj.js | 顾家家居 | gjjj | 小程序抓包 identityValue&openid&unionid |
| jdfls.js | 京东福利社 | jdfls | 抓包 KUMI-TOKEN&PROJECT-ID |
| htmwg.js | 海底捞活动 | htmwg | 抓包 Authorization&uuid |
| hellobike_welfare.js | 哈啰出行 | HELLOBIKE_CK | HAR→node grab_hellobike_ck.js |
| ks_nebula_daily.js / ks_duck_signin.js | 快手极速版 | ks_ck | 抓包（密码登录已死） |
| kugou_concept_daily.js / kugou_withdraw.js | 酷狗概念版 | KG_CK | 扫码工具/抓包 |
| opple_daily.py | 欧普照明 | OPPLE_TOKEN | 抓包 JWT |
| lvdi_zunxiang_signin.js | 绿地尊享 | LD_ACCOUNTS | **账密（免抓包）** |
| rainyun_signin.js | 雨云 | RAINYUN_CK | 抓包 |
| zippo.js / hqcsh.js / mpcbh.js / mswefls.js / yshyjlb.js / xiaotiane_daily.js | 其余 | 见各脚本头注释 | 抓包 |

> 龙湖依赖 lhbili/ 滑块库（部署时需一并平铺上传）。
> 抓包工具在 tools_lib/（OPPO取CK面板、龙湖取Token、哈啰HAR提取等）。
