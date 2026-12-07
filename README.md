# 店铺运营助手 (`taobao-ops-assistant`)

**淘宝 / 天猫纯运营只读数据助手** —— 打通 **生意参谋 + 万相台 + 达摩盘**，提供本地零代码 Web 控制台、AI 助手（MCP）联动与一键离线脱敏战报。

[![Platform](https://img.shields.io/badge/Platform-macOS%20%7C%20Windows-blue)](#3-分钟零代码上手)
[![Python](https://img.shields.io/badge/Python-3.10%2B%20%7C%20uv-green)](#3-分钟零代码上手)
[![MCP Ready](https://img.shields.io/badge/MCP-Claude%20%7C%20Cursor%20%7C%20Codex-purple)](#离线脱敏战报与-ai-团队模板)
[![Read-Only](https://img.shields.io/badge/Security-100%25%20Read--Only-orange)](#安全边界与本机隐私)
[![License: MIT](https://img.shields.io/badge/License-MIT-lightgrey)](LICENSE)

---

## 界面预览

> 下方截图均使用模拟脱敏数据生成，不含任何真实店铺信息。

**本地 Web 控制台（三平台连接体检 + 一键接入 AI 助手）**

![本地 Web 控制台预览](docs/images/web-console.png)

**离线脱敏 HTML 复盘战报（单文件双击即看，可直接发群/发老板）**

![离线脱敏 HTML 战报预览](docs/images/masked-report.png)

---

## 为什么用这个工具？

日常做店需要在多个后台之间来回切换、手动导表、再复制数据喂给 AI 分析。**店铺运营助手**把高频取数与分析动作收口到本地：

| 核心模块 | 解决什么问题 | 核心产出 |
| :--- | :--- | :--- |
| **生意参谋** | 全店日检/周复盘、单品深度诊断、异常预警 | 经营概览、七页单品诊断报告、缺货/限流预警 |
| **万相台** | 评估投放 ROI、排查烧钱计划、反查单品推广 | 广告分日战报、低效/下架亏损排查 Excel |
| **达摩盘** | 自定义人群与竞品报表频繁手动导出 | 请求抓包转模板、一键替换日期复跑出表 |
| **AI & 战报** | 汇报怕泄露核心数据、AI 写报告不懂团队口径 | 匿名化离线 HTML 战报、MCP 直连、自定义分析模板 |

> [!IMPORTANT]
> **全程 100% 只读：** 本工具仅基于你本机 Chrome 的已有登录态读取报表数据。任何调整预算、修改出价、启停计划等写操作，均需由你本人回到官方后台执行。

---

## 3 分钟零代码上手

### 第 1 步：下载解压并双击启动
1. 确保电脑已安装 **Python 3.10+** 或 **[uv](https://docs.astral.sh/uv/)**，并用 **Chrome 浏览器** 登录需要取数的后台（[生意参谋](https://sycm.taobao.com/) / [万相台](https://one.alimama.com/) / [达摩盘](https://dmp.taobao.com/)）。
2. 前往 [Releases 最新版本](https://github.com/CClishan/taobao-ops-assistant/releases/latest) 下载压缩包并完整解压（开发者也可直接 `git clone`），双击对应系统的启动脚本（首次启动会自动联网安装依赖，运行期间请保持终端窗口和 Chrome 开启）：
   * **macOS：** 双击 `启动运营助手.command`
   * **Windows：** 双击 `启动运营助手.bat`（首次使用需在网页「连接体检」中按指引安装 Chrome 取数桥，详见 [取数桥安装步骤](extension/README.md)）

### 第 2 步：连接体检与接入 AI
1. 浏览器自动打开本地控制台后，进入 **「连接体检」** 点击 **「开始连接体检」**，确认目标平台亮起绿色 **「连接正常」**。
2. 如需配合 AI 分析，点击 **「一键接入 AI 助手」**（支持 **Claude Code、Claude Desktop、Cursor、Codex**），随后完全退出并重启对应的 AI 客户端即可生效。

### 第 3 步：一键取数或生成报告
* **图形界面取数：** 进入 **「一键取数与战报」** 选择日期范围，直接拉取店铺概览、单品诊断或广告报表。
* **AI 协同分析：** 在 **「AI 提问词库」** 复制预设提示词发给 AI 助手，即可让它自动调用工具取数并输出复盘结论。

---

## 三大平台功能详解

### 1. 生意参谋 · 全店经营与单品诊断
* **店铺日检与周复盘：** 选定日期快速拉取支付金额、日均访客、转化率与退款数据；支持交由 AI 助手按团队模板自动补齐环比/周比数据。
* **七页单品诊断：** 输入宝贝 ID、货号或标题关键词，选择前后各 `7 / 15 / 30` 天对比周期。取数后点击 **「复制给 AI 出七页报告」**，即可生成交互式诊断网页与执行跟踪表（支持联动万相台在投计划与达摩盘人群数据）。
* **问题预警与专项溯源：** 勾选问题预警，同步查看实时缺货、高价限流与商品质量问题计数；退款来源追溯与客服接待复盘也可直接向 AI 提问触发分析。

### 2. 万相台 · 投放效益与亏损排查
* **广告投放复盘：** 支持昨天、近 7 天、近 14 天或自定义时间段，汇总总花费、归因成交额、投产比（ROI）及分日趋势。
* **亏损计划排查：** 自动筛出 **高花费低投产计划**、**高花费零转化关键词** 以及 **商品已下架但仍在投放的单元**，支持一键导出 Excel 回后台逐条核查。
* **单品推广反查：** 输入宝贝 ID，透视其当前挂载的所有推广计划及对应花费、点击、加购与成交明细。

> [!NOTE]
> **数据口径提示：** 对比不同日期时请保持归因窗口一致；最近一天的成交数据可能存在平台回填延迟，自然流量通常晚两天更新，做深度复盘时建议以数据完全稳定的日期为准。投产比仅反映归因成交与广告花费之比，核算实际净利请结合商品毛利、退款率与履约成本。

### 3. 达摩盘 · 抓包存模板，日后一键出表
1. 进入 **「达摩盘取数盒」**，按四步指引在 Chrome 中复制一条目标报表请求。
2. 粘贴至控制台并点击 **「试跑并导出表格」**，可在线预览前 20 行数据并下载完整 Excel / CSV。
3. 试跑成功后输入易识别的模板名称保存；日后只需选中该模板、按原报表支持的格式替换日期条件，即可免抓包复跑出表。

> [!TIP]
> 模板完全复用你当前 Chrome 账号的权限。若遇平台报表改版、接口失效或取数桥未登记，请先在 Chrome 确认达摩盘页面可正常查询，再重新复制请求或从后台导出。

---

## 离线脱敏战报与 AI 团队模板

### 离线战报与安全脱敏分享
* **独立离线文件：** 生成战报后点击 **「打开战报预览」**，下载的 `.html` 为单文件结构，发给老板或同事后双击即可离线打开查看，无需部署服务器。
* **一键脱敏分享：** 勾选 **「脱敏分享」** 后，系统会自动将店铺名、推广计划及商品标识替换为匿名代号，核心金额转换为近似值，同时完整保留转化率、ROI 与趋势曲线。七页单品报告同样支持通知 AI 以脱敏模式生成。
* **AI 深度解读：** 点击 **「复制给 AI 解读」** 会自动附带战报路径与分析指令（若所用 AI 客户端不支持读取本地路径，直接将 HTML 文件作为附件拖入对话框即可）。

### 自定义团队分析模板
在 **「团队模板与排障」** 中可新建周报或月报规范（首行以 `# 周报` 命名，正文写明核心关注指标、对比周期、报告结构与汇报对象）。保存后 AI 助手在分析前会优先读取该规范，且工具升级时配置自动保留：
* **macOS 存放路径：** `~/.taobao-cli/分析要求/`
* **Windows 存放路径：** `%LOCALAPPDATA%\taobao-cli\分析要求\`

---

## 常见问题与排障

1. **取数中途卡住或无数据：** 先打开 Chrome 确认对应后台页面能正常加载；若出现滑块验证码或排队提示，请在浏览器中手动完成验证后重试。
2. **连接检测未通过：** 返回 **「连接体检」** 重新检测；Windows 用户请确认取数桥服务已启动，若移动过工具包文件夹路径，需按页面提示重新加载浏览器扩展。
3. **一键导出排障日志：** 若问题仍未解决，前往 **「团队模板与排障」** 点击 **「导出排障日志」**，桌面会自动生成一份诊断 ZIP 包（仅包含近期运行状态、耗时与环境摘要，不含敏感经营明细）。更多细节请参阅 [常见问题.md](常见问题.md)。

---

## 安全边界与本机隐私

* **纯本地运行：** Web 控制台仅绑定本机回环地址（`127.0.0.1`），所有报表数据、缓存与分析模板均存储在本地磁盘。
* **最小权限与请求净化：** 读取达摩盘复制的请求时，会自动剥离敏感登录请求头；系统内置域名白名单与写操作拦截机制，任何外部域名请求或疑似修改动作均会被直接阻断。
* **熔断保护：** 一旦检测到账号登录失效、切换账号或触发平台安全验证，当前取数任务会立即停止。

---

## 开发者与 CLI 命令行用法

<details>
<summary>点击展开完整 CLI 命令列表（兼容旧版脚本）</summary>

请在工具包根目录下运行以下命令（Windows 用户请将 `scripts/*.sh` 替换为对应的 `scripts\tb.cmd`、`scripts\sycm.cmd`、`scripts\alimama.cmd`、`scripts\dmp.cmd`）：

```bash
# Web 控制台与系统自检
scripts/tb.sh web --port 0 --no-open
scripts/tb.sh mcp --check
scripts/tb.sh guide --where
scripts/tb.sh log export

# 生意参谋 (SYCM)
scripts/sycm.sh doctor
scripts/sycm.sh home-table --raw --out overview.json
scripts/sycm.sh item-list --limit 10
scripts/sycm.sh problem-alarm
scripts/sycm.sh item-report --item-id 123456789 --days 7

# 万相台 (Alimama)
scripts/alimama.sh doctor
scripts/alimama.sh daily-brief --out brief.json
scripts/alimama.sh waste-check --xlsx waste.xlsx
scripts/alimama.sh item-check --item 123456789
scripts/alimama.sh report-html --input brief.json --mask --out report.html

# 达摩盘 (DMP)
scripts/dmp.sh doctor
scripts/dmp.sh from-curl request.txt --rows data.list --xlsx dmp.xlsx
scripts/dmp.sh recipe list
```

* `report-html --mask` 用于生成脱敏版离线 HTML 战报。
* 原有基于 `damopan_cli.py` 或 `scripts/damopan.sh` 的自动化脚本可继续沿用 `doctor`、`api`、`from-curl` 与 `self-check` 子命令；新任务推荐使用 `scripts/dmp.sh` 以支持模板保存与 Excel 导出。

</details>

---

## 许可与致谢

本项目基于 [MIT License](LICENSE) 开源。底层取数架构与三平台核心功能参考了 Rakel 的 `alimama-cli` 与 `sycm-cli`，相关版权与声明随包完整保留于 [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)。
