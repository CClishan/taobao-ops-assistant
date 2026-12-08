# 店铺运营助手 (`taobao-ops-assistant`)

**把生意参谋、万相台和达摩盘的只读数据拉到本地，接给网页控制台或 AI 助手直接分析。**

平时看店最烦的不是分析数据，而是每天在三个后台之间来回导出表格、手动打码脱敏、再喂给 AI 写复盘。我把自己日常的取数动作收成了这个本地工具：**只要你本机 Chrome 已经登录了后台，双击脚本就能把数据接出来，全程 100% 只读，数据不经过任何第三方服务器。**

![本地 Web 控制台预览](docs/images/web-console.png)

![离线脱敏 HTML 战报预览](docs/images/masked-report.png)

> 上方截图均使用模拟脱敏数据生成，不含任何真实店铺信息。

## 它能帮你做什么？

* **三后台数据打通**：
  * **生意参谋**：店铺日检与周复盘、商品排行、异常预警、退款与客服复盘、单品诊断。
  * **万相台**：投放日检、低效计划与零转化关键词排查、单品推广反查。
  * **达摩盘**：把你在 Chrome 里复制的真实报表请求存成模板，之后换个日期就能一键复跑出表。
* **网页控制台 + AI 直连（MCP）**：自带本地网页控制台（`127.0.0.1`），点几下就能出交互式诊断页；也支持一键接入 **Claude Code / Cursor / Codex**（MCP 服务名 `shopdata`），让 AI 直接调工具查数。
* **一键生成脱敏战报**：勾选「脱敏分享」后，自动把店铺名、计划名替换成匿名代号，金额做近似处理，导出单文件 HTML，直接发微信群或给合伙人看也不用担心漏底牌。
* **100% 本地只读，绝不乱改后台**：内置域名白名单与写操作拦截，**不改预算、不调出价、不停计划**；所有报表与缓存全留在本机硬盘；遇到平台登录失效或滑块验证立刻中止，绝不硬刷。

## 3 分钟跑起来（无需敲命令）

1. **下载解压**：前往 [Releases 页面](https://github.com/CClishan/taobao-ops-assistant/releases) 下载最新的 `taobao-ops-assistant-v1.0.0.zip` 并完整解压。
2. **登录后台**：打开本机 Chrome，正常登录你需要用到的生意参谋 / 万相台 / 达摩盘账号。
3. **双击启动**：
   * **macOS**：双击 `启动运营助手.command`（多数情况直接复用本机 Chrome 登录态即可）。
   * **Windows**：双击 `启动运营助手.bat`（首次使用按页面提示装一下 Chrome 取数桥）。
4. **体检与接入**：浏览器弹出控制台后，点「开始连接体检」确认绿灯；如果要用 AI 分析，点「一键接入 AI 助手」，然后彻底重启你的 AI 客户端即可。

> 遇到连接或权限报错，可以先看 [常见问题.md](./常见问题.md)。习惯用终端的开发者，往下翻有完整的 CLI 命令说明。

## 进阶：命令行用法（CLI）

日常看店直接用网页控制台或 AI 对话就够了，不需要记命令。如果你习惯写脚本定时跑数，或者想在终端里直接调试，可以展开下面这组常用命令。

请在工具包根目录下运行（Windows 用户请把 `scripts/*.sh` 换成对应的 `scripts\tb.cmd`、`scripts\sycm.cmd`、`scripts\alimama.cmd`、`scripts\dmp.cmd`）：

<details>
<summary>点击展开 CLI 常用命令速查</summary>

```bash
# 1. 检查本机 Chrome 登录态与三平台连通性
# （对应控制台里的「开始连接体检」）
scripts/sycm.sh doctor
scripts/alimama.sh doctor
scripts/dmp.sh doctor
scripts/tb.sh mcp --check

# 2. 拉取生意参谋数据（日检 / 单品诊断）
scripts/sycm.sh home-table --raw --out overview.json
scripts/sycm.sh item-report --item-id <宝贝ID> --days 15

# 3. 拉取万相台数据（投放日检 / 导出脱敏 HTML 战报）
scripts/alimama.sh daily-brief --out brief.json
scripts/alimama.sh report-html --input brief.json --mask --out ./report.html

# 4. 复跑已保存的达摩盘报表模板
scripts/dmp.sh recipe list
scripts/dmp.sh from-curl request.txt --rows data.list --xlsx dmp.xlsx

# 5. 以 MCP Server 模式启动（供 Claude Code / Cursor / Codex 调用）
# 日常更推荐控制台里点「一键接入 AI 助手」
scripts/tb.sh mcp --check
```

* `report-html --mask` 用于生成脱敏版离线 HTML 战报。
* 原有基于 `damopan_cli.py` 或 `scripts/damopan.sh` 的自动化脚本可继续沿用；新任务推荐使用 `scripts/dmp.sh`。

</details>

---

## 许可与致谢

本项目基于 [MIT License](LICENSE) 开源。底层取数架构与三平台核心功能参考了 Rakel 的 `alimama-cli` 与 `sycm-cli`，相关版权与声明随包完整保留于 [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)。
