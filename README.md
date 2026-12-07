# 店铺运营助手

用生意参谋看店铺生意和单品表现，用万相台看广告钱花得值不值，用达摩盘查人群和竞品。在本机网页直接取数、下载报表，也可以把问题交给你的 AI 助手分析、写战报。全程只读，调整预算、出价和计划需要你自己在后台操作。

## 3 分钟零代码开用

1. **登录后台，双击启动。** 用 Chrome 登录要取数的平台，解压整个工具包。Mac 双击 `启动运营助手.command`，Windows 双击 `启动运营助手.bat`。网页会自动打开。Windows 首次需在「连接体检」按步骤装 Chrome 取数桥。电脑需预先装好 Python 3.10+ 或 uv。第一次启动会联网准备依赖，平时使用保持启动窗口和 Chrome 打开。 [生意参谋](https://sycm.taobao.com/) · [万相台](https://one.alimama.com/) · [达摩盘](https://dmp.taobao.com/) · [取数桥安装步骤](extension/README.md) · [Python](https://www.python.org/downloads/) · [uv](https://docs.astral.sh/uv/getting-started/installation/)
2. **确认绿灯，接入 AI。** 在「连接体检」点「开始连接体检」。用到的平台显示绿色「连接正常」后，就可以取数。想用 Codex、Claude Code、Claude Desktop 或 Cursor，就点「一键接入 AI 助手」，完全退出并重开它。网页会显示哪些助手已接入。
3. **取数或复制问题。** 在「一键取数与战报」选日期，拉取店铺概览、单品数据或广告战报。在「AI 提问词库」也可以挑一句现成的问题，复制发给自己的 AI 助手。

## 生意参谋 · 看全店经营和单品诊断

- **店铺日检和周复盘。** 选日期，查支付金额、日均访客、转化和退款。需要和前一周比时，可以把经营数据交给 AI 助手按团队模板补数和复盘。
- **七页单品诊断。** 填宝贝 ID 或货号、标题关键词，选前后各 7、15 或 30 天。取数后点「复制给 AI 出七页报告」，让助手根据数据生成诊断网页和执行跟踪表。需要时可再查万相台在投计划和达摩盘人群报表。
- **问题预警、退款和客服质检。** 勾选问题预警，随经营概览一起看实时缺货、高价限流和质量问题计数。想追溯退款来源或复盘客服接待，可以直接问 AI 助手，请它按对应分析方法取数。

## 万相台 · 看钱花得值不值

- **广告复盘。** 选昨天、近 7 天、近 14 天或自定义范围，看总花费、归因成交额、投产比和分日趋势。
- **亏损排查。** 找出高花费低投产计划、高花费零转化关键词，以及仍在投但商品可能已经下架的单元。下载 Excel，逐条回后台复核。
- **单品反查。** 填入宝贝 ID，看它目前在哪些计划投放，以及所选日期的花费、点击、加购和成交。

比较日期时用同一个归因窗口。最近一天的成交还可能回填。自然流量通常晚两天，分析时以数据齐全的日期为准。投产比反映归因成交额与广告花费的比例。判断盈利还要看毛利、退款和其他成本。

## 达摩盘 · 抓一次存模板，以后点一下出表

在「达摩盘取数盒」按四步指引去 Chrome 复制一条报表请求，粘贴后点「试跑并导出表格」。网页显示前 20 行，可下载完整 Excel 或 CSV。填写一个容易认的模板名称，试跑成功后就能保存。下次选中这份模板，按原报表支持的方式替换日期等条件，就能复跑出表。

模板使用你当前在 Chrome 已登录的账号和报表权限。报表页面变了、报表打不开，或取数桥未登记该报表时，先回达摩盘确认页面能正常查询，再重新复制或从后台直接导出。

## 把战报发给老板或团队

生成后点「打开战报预览」。下载的 HTML 是一个独立文件，收件人双击就能离线查看。勾选「脱敏分享」时，战报会把店铺、计划和商品标识替换成匿名名称，金额改为近似值，保留比率和趋势。发送前打开成品核对，群里只发脱敏 HTML。网页上的核心指标和原始数据仍供本机核对。

「复制给 AI 解读」会带上战报位置和解读要求。AI 助手无法读本机文件时，把这份战报作为附件发给它。发送范围由你决定。

七页单品报告也支持脱敏。请 AI 助手用脱敏模式出报告，并打开成品核对文字和数字后再分享。

## 让 AI 按团队习惯写报告

在「团队模板与排障」新建周报或月报模板。第一行写 `# 周报` 这样的主题名，下面写清楚要看的指标、对比范围、报告结构和交付对象。保存后 AI 助手会在分析前优先读团队要求。Mac 默认存到 `~/.taobao-cli/分析要求/`，Windows 存到 `%LOCALAPPDATA%\taobao-cli\分析要求\`。页面会显示本机的实际路径，升级工具时继续使用同一份。

## 取数卡住时

1. 打开 Chrome，确认你能在目标后台看到报表。有验证码或排队提示时，先在 Chrome 处理并稍等。
2. 回「连接体检」重查。Windows 检查取数桥是否开启。插件文件夹移动过时，按页面提示重新加载。
3. 仍然失败时，在「团队模板与排障」点「导出排障日志」。桌面会出现一份 ZIP，方便发给技术同事。网页导出的日志包只保留近期运行状态、耗时和环境摘要。 [常见问题](常见问题.md)

## 只读和本机隐私

运营助手只在这台电脑的本机地址打开。取数使用 Chrome 已有的登录状态，按平台现有权限读取，报表和团队模板留在本机。达摩盘复制的请求会丢弃其中的登录请求头，外部域名和疑似写操作会被拦截。遇到登录失效、账号变化或平台验证时，当前取数会停止。任何预算、出价和计划的改动都需要在原后台操作。

<details>
<summary>命令行用法与旧版兼容</summary>

在工具包目录中运行。Windows 使用对应的 `scripts\tb.cmd`、`scripts\sycm.cmd`、`scripts\alimama.cmd`、`scripts\dmp.cmd`。

```bash
scripts/tb.sh web --port 0 --no-open
scripts/sycm.sh doctor
scripts/sycm.sh home-table --raw --out overview.json
scripts/sycm.sh item-list --limit 10
scripts/sycm.sh problem-alarm
scripts/sycm.sh item-report --item-id 123456789 --days 7
scripts/alimama.sh doctor
scripts/alimama.sh daily-brief --out brief.json
scripts/alimama.sh waste-check --xlsx waste.xlsx
scripts/alimama.sh item-check --item 123456789
scripts/alimama.sh report-html --input brief.json --mask --out report.html
scripts/dmp.sh doctor
scripts/dmp.sh from-curl request.txt --rows data.list --xlsx dmp.xlsx
scripts/dmp.sh recipe list
scripts/tb.sh mcp --check
scripts/tb.sh guide --where
scripts/tb.sh log export
```

`report-html --mask` 生成脱敏 HTML。已有 `damopan_cli.py` 或 `scripts/damopan.sh` 的脚本可以继续用原来的 `doctor`、`api`、`from-curl` 和 `self-check`。新用法用 `scripts/dmp.sh` 可加保存模板或 Excel 导出。

</details>

## 许可与致谢

本项目使用 MIT 许可。取数底座和三平台功能参考了 Rakel 的 `alimama-cli` 与 `sycm-cli`，其 MIT 版权与许可说明随包保留。 [项目许可](LICENSE) · [第三方许可](THIRD_PARTY_NOTICES.md)
