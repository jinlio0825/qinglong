# 普通业务脚本

本目录保存普通业务脚本及必要的运行辅助模块，使用 Cookie、账号密码或应用登录 token 等配置。小蚕小程序 `xc_mini.py`、小蚕 APP `xc.py`、中国联通 `china_unicom.py` 和中国移动 `china_mobile.py` 的入口都保留在本目录。

## 使用方法

1. 在青龙订阅中保留目录层级，不把本目录文件移动或改名。
2. 阅读选定脚本头部的依赖和环境变量说明，在青龙中配置自己的账号。
3. 根据实际需要启用任务。已有任务以面板现有定时、命令和启停状态为准，不按脚本默认 cron 批量覆盖。
4. 不批量执行全目录来验证；先对单个账号、单个脚本检查配置。

常见 Python 依赖包括 `requests`、`pycryptodome`、`curl_cffi`，以各脚本实际导入为准。JavaScript 脚本使用 Node.js，浏览器自动化类脚本另需各自声明的依赖。

## 主要配置

| 脚本 | 用户配置 |
| --- | --- |
| `xc_mini.py` | `XC_DATA`：当前账号 JSON 数组 |
| `xc.py` | `XCBWC_DATA`：当前账号 JSON 数组；恢复自归档，未实跑验证，不自动启用 |
| `checkIn_Quark.py` | `COOKIE_QUARK` |
| `pojie52.py` | `PJ52_COOKIE`，按需提供 `PJ52_TOKEN` |
| `gityx_checkin.py` | `GITYX_COOKIE`：Git游戏登录后的 Cookie，每行一个账号 |
| `bodian.py` | 波点音乐 `BD_ACCOUNTS`，每行一份 JSON。查询金币、普通签到、最多一次免费抽奖和一次普通宝箱。 |
| `kuaiyin.py` | 快音 `KY_ACCOUNTS`，每行一份 JSON，另配 `KY_SIGN_KEY`。查询钱包、每日签到、打卡、全球红包签到、可领宝箱。 |
| `caoyuanyun.py` | 草原云 `CYY_NATIVE_TOKEN`，每行一个原生令牌。`CYY_CHECKIN_ACTIVITY_ID` 默认 `1`，以当前活动为准。 |
| `huangguo.py` | 黄果短剧 `HG_INITDATA`，每行一份本人 Telegram 小程序原始 initData，保留整串编码。查询果币、连签和今日签到状态。 |
| `rainyun_new.py` | `RAINYUN_USER` / `RAINYUN_PASS`，或 `RAINYUN_CONFIG` 私有配置文件；不再提供内置账号 |
| `kuwo_music.py` | 账号配置见脚本；通知接收方通过 `PUSH_PLUS_TOKEN` 指定，未配置则跳过推送 |

验证码服务参数和应用级协议常量与用户会话凭据不同。个人密码、Cookie、access/refresh token 不要写入公开源码或提交日志。

### 波点音乐和快音的账号格式

四个新入口使用 `requests`，都依赖同目录的 `_daily_activity.py`。配置一行对应一个账号，先用单个账号核对结果。以下仅展示字段名，字符串用自己的有效配置替换。

波点音乐 `BD_ACCOUNTS` 使用同一账号的 H5 会话参数。`uid` 和 `token` 来自当前登录会话，还需对应的请求头 `payload` 与任务参数 `kwflag`。普通奖励请求之间间隔 16 秒。

```json
{"uid":"用户编号","token":"H5 会话令牌","payload":"对应的 payload","kwflag":"对应的 kwflag"}
```

快音 `KY_ACCOUNTS` 使用 Android 客户端的账号与版本信息。另在私有环境中配置有效的 `KY_SIGN_KEY`（`grape` 签名密钥）。缺少密钥时脚本会在请求前退出。钱包余额以元显示，任务金币另行显示。

```json
{"access_token":"登录令牌","device_id":"设备编号","app_v":"应用版本","client_v":"客户端版本","utm":"渠道标识"}
```

## 辅助模块不是独立任务

- `_align.js`、`_lock.js`：酷狗脚本的对时和单实例控制依赖，保留在本目录，不创建定时任务。
- `_daily_activity.py`：负责账号隔离、请求和状态校验，随对应入口一同部署。
- `notify.py`、`sendNotify.js`：通知辅助模块，不作为独立签到任务启用。

## 发布与更新

源码存在不代表接口当前可用或已实测。更新前备份任务命令、定时和启停状态；更新后按完整脚本路径逐项核对，不能只按文件名合并多个任务。

其他目录：[小程序业务脚本](../yyb_scripts/README.md)、[待适配业务脚本](../pending/README.md)、[仓库说明](../README.md)。
