# others.md — 根目录工具脚本说明

根目录的脚本不属于 93 站清单（站点适配/会员签到），是**基础设施与监控类**工具。
`_*.py` 为开发临时脚本，不入库。

## 签到/任务类

| 脚本 | 说明 |
|---|---|
| `nodeseek_checkin.py` | NodeSeek 论坛签到。纯 HTTP（curl_cffi + NODESEEK_COOKIE），cookie 30 天有效；登录有 Turnstile，失效时用 patchright 续期（`.ai/ns_capture.py`） |
| `aliyun.py` | 阿里云盘签到，凭据 `aliyunWeb_data` |
| `xxyx.py` | 晓晓星（心享星）任务，凭据 `xxyx_token` |
| `xc.py` / `xc_mini.py` / `xc.js` | 小蚕（xc_app/xc_mini/xc.js 三形态）。⚠️ `gw/gwh.xiaocantech.com` 有腾讯云 WAF TLS 指纹校验，须 curl_cffi impersonate="chrome"。xc.py 为纯 App 版，xc_mini.py 为小程序版 |
| `52破解签到.py` | 吾爱破解签到（已收编入 scripts/pojie52.py，此处为原版） |
| `SMZDM_checkin.py` | 什么值得买（已收编入 scripts/，此处为原版） |
| `checkIn_Quark.py` | 夸克网盘（已收编入 scripts/，此处为原版） |
| `sfsy.py` | 顺丰速运（已收编入 scripts/） |
| `电信全任务.py` / `移动全任务.py` / `联通全套任务本.py` | 三大运营商（已收编入 scripts/china_*.py） |

> 标注「已收编」的脚本在 scripts/（或 code_scripts/）有整理后的副本，
> 根目录保留原版仅为兼容青龙里已建的旧任务路径。

## 监控/信息类

| 脚本 | 说明 |
|---|---|
| `金价监控.py` | 金价监控推送 |

## 环境变量一览（这些脚本用到的）

| 变量 | 脚本 |
|---|---|
| `NODESEEK_COOKIE` | nodeseek_checkin.py |
| `aliyunWeb_data` | aliyun.py |
| `xxyx_token` | xxyx.py |
| `XC_DATA` | xc.py / xc_mini.py |
| `CT_TOKEN` / `CT_WHEEL` / `CT_FEED` | 电信全任务 |
| `chinaUnicomCookie` | 联通全套任务本 |
| `sfsyUrl` | sfsy.py |
| `COOKIE_QUARK` | checkIn_Quark.py |
| `SMZDM_COOKIE` | SMZDM_checkin.py |
| `PJ52_TOKEN` | 52破解签到 |
| `DD_BOT` | 各脚本 PushPlus/钉钉推送 |

## 不建议动的

- `_*.py`：组装/重命名/清理用的临时脚本，跑完即弃
- `xc.js`：Surge/Loon 用的 JS 版，青龙不加载
