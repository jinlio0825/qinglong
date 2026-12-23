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
| `tenvideo.py` | `TENVIDEO_COOKIE`：本人腾讯视频金币中心完整 Cookie，每行一个账号，需包含 `v_vusession`、`vqq_vusession` 或 `vusession`。默认每天 08:37。 |
| `oppo_store.py` | `OPPO_COOKIE`；按北京时间核对当期签到日历，过期时重新发现一次，无法确认则跳过签到，继续独立任务。 |
| `glados_checkin.py` | `GLADOS_COOKIE`；运行 `python3 glados_checkin.py status` 只读核对，扣分或未确认时先查询，勿重复提交。 |
| `china_mobile.py` | 沿用 `ydyp`，翻倍云朵只查询。可在 `MCLOUD_REVIVAL_ACCOUNTS` 每行填一个已确认领取条件的手机号，对应 `ydyp` 第二段；不填不请求复活卡奖励。 |
| `zeekr.py` | `ZEEKR_ACCOUNTS`；默认查询本月极值、极分入账，设 `ZEEKR_MONTHLY=0` 关闭。`ZEEKR_SAVE_ENERGY=1` 启用按减碳任务留球，默认关闭。 |
| `qqmusic.js` | QQ 音乐 `QQMUSIC_ACCOUNTS`，签到、签到奖励、已可领普通任务和金币余额。Node.js 18+。 |
| `pdd_bybt.py` | 拼多多百亿补贴会员 `PDD_BYBT_ACCOUNTS`，普通打卡、连签和积分查询，跳过抽奖日。 |
| `bodian.py` | 波点音乐 `BD_ACCOUNTS`，每行一份 JSON。查询金币、普通签到、最多一次免费抽奖和一次普通宝箱，可选餐点奖励。 |
| `kuaiyin.py` | 快音 `KY_ACCOUNTS`，每行一份 JSON，另配 `KY_SIGN_KEY`。查询钱包、每日签到、打卡、全球红包签到、可领宝箱。 |
| `caoyuanyun.py` | 草原云 `CYY_NATIVE_TOKEN`，每行一个原生令牌。`CYY_CHECKIN_ACTIVITY_ID` 默认 `1`，以当前活动为准。 |
| `huangguo.py` | 黄果短剧 `HG_INITDATA`，每行一份本人 Telegram 小程序原始 initData，保留整串编码。查询果币、连签和今日签到状态。 |
| `weread.py` | `WEREAD_ACCOUNTS`：每行 `wr_vid#wr_skey`，同一 vid 只用最后一条，逐账号独立会话。`WEREAD_PREFER_COIN=2` 优先书币。 |
| `rainyun_new.py` | `RAINYUN_USER` / `RAINYUN_PASS`，或 `RAINYUN_CONFIG` 私有配置文件。Python 入口需要 Pillow。 |
| `kuwo_music.py` | 账号配置见脚本；通知接收方通过 `PUSH_PLUS_TOKEN` 指定，未配置则跳过推送 |

验证码服务参数和应用级协议常量与用户会话凭据不同。个人密码、Cookie、access/refresh token 不要写入公开源码或提交日志。

### 微信读书和雨云

- 微信读书的日常阅读领奖不受星期限制。周活动按北京时间判断，默认关闭。`WEREAD_FLIP=1` 在周二每次运行最多使用一次已有翻牌机会，重复运行可能继续消耗次数。`WEREAD_SHELF=1` 在周五将本期限免书单中已领取且不在书架的书同步入架，不购买、不邀请助力。会话过期时更新原配置，不另存密钥。
- 雨云 Python 和 JS 入口遇到明确的绑定要求时，先到账号设置检查；读不到余额显示“未读取”，不作为 0 分。Python 入口在绑定受阻或签到状态不明时也会跳过该轮提现。

### 腾讯视频、移动云盘与极氪

- 腾讯视频仅执行大转盘、盲盒、老虎机三个活动的每日登录任务。不会抽奖或消耗金币。进度确认不代表金币已到账，收益以客户端明细为准。
- 移动云盘在领取后复查余额，首次回执和余额变化均确认后，若还有待领云朵，最多再领一次。未启用复活卡奖励时不提交该操作，待领奖品仍只提示。
- 极氪月度数据仅统计当月入账，不是总余额。分页不全时显示未确认。开启留球后，仅在减碳任务未完成且所选能量足够 2000g 时领取；能量能否跨天保留尚未验证。

### QQ 音乐和拼多多百亿补贴

两个变量均为每行一个 JSON 对象，使用本人当前登录会话，替换示例中的占位值。会话失效需手动更新。首次运行后到对应活动页核对状态与余额。

- `QQMUSIC_ACCOUNTS`：`{"uin":"数字账号","qm_keyst":"会话值"}`。uin 只填数字，不含前缀 `o`。只领取已可领的奖励，不自动抽奖、提现或完成广告任务。
- `PDD_BYBT_ACCOUNTS`：`{"uid":"数字用户ID","cookie":"完整 Cookie","ua":"对应 User-Agent"}`。uid 使用会员页的 `pdduid`，与 Cookie 中的 `pdd_user_id` 一致。需要时同一行可添加 `anti_token` 对应会话的 `anti-token` 请求头。仅在明确识别今日普通打卡档位时提交，结果未知先在会员页核对。

### 波点音乐和快音的账号格式

四个新入口使用 `requests`，都依赖同目录的 `_daily_activity.py`。配置一行对应一个账号，先用单个账号核对结果。以下仅展示字段名，字符串用自己的有效配置替换。

波点音乐 `BD_ACCOUNTS` 使用同一账号的 H5 会话参数。`uid` 和 `token` 来自当前登录会话，还需对应的请求头 `payload` 与任务参数 `kwflag`。普通奖励请求之间间隔 16 秒。

在单个账号 JSON 中加 `"dine":true`，可在餐点时段领取普通餐点和连续吃饭奖励，默认关闭。不补领错过的餐点，不做广告升级和翻卡。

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
