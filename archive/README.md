# archive — 历史版本

> 存放**不再使用、但有参考价值**的脚本。
> 不是废弃品：里面的签名算法、加密流程、接口链路是抓包逆向出来的，
> 重写要花好几天。留着是为了以后能直接翻出来复用或对照。

---

## 目录

| 目录 | 内容 | 为什么留 |
|---|---|---|
| `code_sites_old/` | 21 个 code 站脚本的**迁移 YYB 之前的版本** | 保留原始逆向实现。当前 `code_scripts/` 里的版本已改成 `POST /wxapp/getCode`，但业务逻辑（登录、签名、签到）可能有差异，出问题时可以对照 |
| `sites_old/` | `xniu.py` 的改造前版本 | 改造前是「每次账密登录换 token」，改造后加了环境变量缓存。旧版留着对照登录流程 |

---

## 什么时候该来这里翻

- **某站接口变了**：先看 `_old` 里的旧实现，可能保留着旧参数格式
- **要复用签名算法**：企迈的 AES-GCM、有赞签名、电信的 RSA/AES 组合等
- **想对比改造前后差异**：比如 `sites_old/xniu.py` 是加缓存之前的样子

---

## 与正式目录的关系

```
code_scripts/          当前在用的 code 站（走 YYB 取码）
code_scripts/pending/  当前没跑通的 code 站
scripts/               当前在用的非 code 站
archive/               历史版本（本目录，不参与运行）
```

青龙里没有任何任务指向 `archive/`。

---

## code_sites_old 的 21 个文件

ambp, auntea_jenny, baiwucha, chinamacro, ctrip, dongfeng_nissan, durex,
faw_toyota, gac_toyota, haagendazs, mawuwang, mi_community, myfoodie,
purcotton, qualcomm_fans, taose, tencentmap, voolga, xinchoyin,
yeye_bupaocha, yili

其中：
- **13 个是旧协议版**：`SERVERS = ["127.0.0.1:8088"]` + `GET /login?appId=`
  （ambp, auntea_jenny, baiwucha, durex, haagendazs, mawuwang, mi_community,
  myfoodie, purcotton, qualcomm_fans, taose, voolga, xinchoyin, yeye_bupaocha, yili）
- **8 个已迁 YYB 但有其他差异**：chinamacro, ctrip, dongfeng_nissan, faw_toyota,
  gac_toyota, tencentmap

---

## 注意

- 这里**不再重复存放**与 `scripts/`、`服务/sites/` 完全相同的文件（已清理 37 个 py + 11 个 md 重复项）
- 这里的脚本**不要再拿去跑**，路径和协议都是旧的
- 要恢复某个站，先看 `code_scripts/` 或 `scripts/` 有没有新版本，没有再考虑从这儿取
