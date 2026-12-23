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
| `rainyun_new.py` | `RAINYUN_USER` / `RAINYUN_PASS`，或 `RAINYUN_CONFIG` 私有配置文件；不再提供内置账号 |
| `kuwo_music.py` | 账号配置见脚本；通知接收方通过 `PUSH_PLUS_TOKEN` 指定，未配置则跳过推送 |

验证码服务参数和应用级协议常量与用户会话凭据不同。个人密码、Cookie、access/refresh token 不要写入公开源码或提交日志。

## 辅助模块不是独立任务

- `_align.js`、`_lock.js`：酷狗脚本的对时和单实例控制依赖，保留在本目录，不创建定时任务。
- `notify.py`、`sendNotify.js`：通知辅助模块，不作为独立签到任务启用。

## 发布与更新

源码存在不代表接口当前可用或已实测。更新前备份任务命令、定时和启停状态；更新后按完整脚本路径逐项核对，不能只按文件名合并多个任务。

其他目录：[小程序业务脚本](../yyb_scripts/README.md)、[待适配业务脚本](../pending/README.md)、[仓库说明](../README.md)。
