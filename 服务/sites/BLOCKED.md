# 站点适配阻塞记录

> 记录「能看懂逻辑、但缺关键输入」而无法完成的站点，以及卡点性质。
> 与 sites.yaml 的 status 保持一致：这些站保持 `todo`，不标记完成。

## 领克（lynkco）

**卡点性质**：缺 App 级签名密钥，非个人凭据。

**技术细节**：
- 接口走阿里云 API 网关：`https://app-api-gw-toc.lynkco.com`
- 每个请求需 `x-ca-signature = Base64(HMAC-SHA256(待签名字符串, AppSecret))`
- 待签名串格式（阿里云标准）：
  ```
  METHOD\nAccept\nContent-MD5\nContent-Type\nDate\n
  (参与签名的 header，每行 "name:value"\n)path(?排序后query)
  ```
- 需要 5 个 App 级常量：`nativeAppKey`、`nativeAppSecret`、`nativeAppCode`、`loginAppCode`、`glDevId`

**为什么拿不到**：
1. 密钥不在开源代码里（源仓库也只留占位符，要求用户自行配置）
2. App 用白盒加密/VMP 壳（`@LDPProtect`），密钥只在 native 方法运行时存在于内存
3. 静态反编译拿不到明文
4. 源仓库作者记录的失败路线：Frida hook 会被检测自杀；IDA native attach 几秒内被反调试发现
5. 成功路线：x86_64 模拟器（带 libndk）+ KVM + jdb 在 `<clinit>` 设断点读字段

**已具备**：
- 签名算法已完全理解，可在拿到密钥后立刻实现
- 源仓库有完整逆向文档：`采集/LynkCoHelper-QingLong/LynkCoHelper/docs/AppSecret_逆向分析记录.md`
- 该文档第 7 节有「一条命令完成提取」的脚本

**继续推进需要**：
- 方案 A：按源仓库文档，搭模拟器跑提取脚本（需 KVM 环境，工作量大）
- 方案 B：直接使用源仓库脚本（它已实现完整流程，只需配密钥）
- 方案 C：若你手上有领克 App 密钥，直接提供即可

**评估**：这是典型的「逆向成本 >> 收益」——为 1 个站的签到去做 APK 动态调试，不划算。
建议优先用源仓库脚本（方案 B），或暂时搁置。
