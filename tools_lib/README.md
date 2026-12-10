# tools_lib — 辅助工具库（2026-12-10 审计后收录）

> 全部源码逐行审计通过
> 审计结论：无助力码、无数据云端上报、无后门

## OPPO 取CK 三件套（短信验证码登录，TOKENSID 约30天）
| 文件 | 说明 |
|---|---|
| oppo_ck_panel.js | 网页面板服务端（node 运行，浏览器操作） |
| oppo_ck_panel.html | 面板界面 |
| oppo_login.js | Chrome CDP 自动化登录核心 |

用法：`node oppo_ck_panel.js` → 浏览器打开面板 → 填青龙信息 → 手机号+验证码 → 自动推送 oppo_ck

## 龙湖天街取Token（token 30天滑动续期）
| 文件 | 说明 |
|---|---|
| grab_longhu_token.js | 从 HAR/cURL 抠 token：`node grab_longhu_token.js xx.har --deploy` |
| TakeToken.cs | 取Token exe 的 C# 源码（3302行，审计通过；exe 未引入） |
| build.bat | exe 打包脚本 |
| 预览-取Token界面.png | exe 界面预览 |

## 快手极速版辅助
| 文件 | 说明 |
|---|---|
| ks_catch_duck.js | 抓小鸭辅助 |
| ks_ios_watch.js | iOS 挂机 |

## 酷狗概念版
| 文件 | 说明 |
|---|---|
| kugou_withdraw.js | 提现辅助（配合 kugou_concept_daily.js） |

## 验证码求解
| 文件 | 说明 |
|---|---|
| cap_solver.py | 通用验证码求解 |
| rainyun_cap.py | 雨云验证码专用 |

## 诊断小工具
_align.js / _lock.js / diag.js / diag2.js — 排错用

## 取CK说明文档
README-OPPO取CK工具.md / 扫码取CK-使用说明.md（酷狗）

---
## 与原仓库的差异
- **无**：所有工具经审计不含助力/邀请/云端上报代码，原文引入未做修改
- 唯一有作者码的 shangou_daily.js（签到脚本，非工具）已单独清理后进 scripts/，其清理版存档 scripts/archive/
