---
name: shopdata
version: "1.0.0"
description: 通过本机已登录的 Chrome，只读分析生意参谋店铺经营、万相台投放与达摩盘报表。适用于店铺日检与周复盘、单品七页诊断、退款归因、浪费排查、人群复盘和脱敏离线战报。
---

# 生意参谋 + 万相台 + 达摩盘运营助手

用户用自然语言提出问题，助手负责取数、核对口径和整理结论。已接入 `shopdata` 时，用 MCP 的 `doctor`、`commands`、`run` 和 `guide`。三个平台共用一个 MCP 服务。首次接入可在终端运行 `scripts/tb.sh mcp install`，然后完全退出并重开 AI 客户端。Windows 使用同名 `.cmd`。

## 三平台工具选择

| 平台 | 适合的问题与常用命令 | 终端入口与说明 |
|---|---|---|
| 生意参谋 `sycm` | 全店大盘 `home-table`、商品排行 `item-list`、退款来源 `refund-origin-analysis`、实时预警 `problem-alarm`、单品七页诊断 `item-report`、客服接待 `reception-list` | `scripts/sycm.sh` · [生意参谋说明](tools/sycm.md) |
| 万相台 `alimama` | 广告花费与投产 `daily-brief`、浪费排查 `waste-check`、单品在投核查 `item-check`、离线广告战报 `report-html` | `scripts/alimama.sh` · [万相台说明](tools/alimama.md) |
| 达摩盘 `dmp` | 人群画像、竞品等有权限的报表。先 `recipe list` 选模板，再 `recipe run` 取数和导出 | `scripts/dmp.sh` · [达摩盘说明](tools/dmp.md) |

## 内置分析方法

先用 `guide` 列出主题，优先使用团队同场景的自定义分析要求。首次接入或取数失败时用 `doctor`，并阅读「常见问题」。命令参数用 `commands` 查。指定账号时在 `run` 填 `account`，让切换和取数一次完成。

- 日体检、周复盘、测款专项、退货归因、广告 ROI、客服质检。[店铺分析工作流](references/analysis-workflows.md)
- 单品诊断报告，从取数、写分析到生成七页网页和执行跟踪表。[单品诊断报告](references/item-report-guide.md)
- 万相台运营日检。[万相台运营日检](references/alimama-daily-review.md)
- 万相台浪费排查。[万相台浪费排查](references/alimama-waste-audit.md)
- 达摩盘 × 万相台联合复盘。[达摩盘 × 万相台联合复盘](references/dmp-alimama-combo.md)
- 连接、登录、权限和排障。[常见问题](常见问题.md)

## 联动取数

- **全店日检与周复盘。** 读「日体检」或「周复盘」。用 `sycm home-table` 看支付、访客和退款，周复盘补上前一周期与 `sycm item-list`。有投放时加 `alimama daily-brief` 看花费和归因成交。
- **单品七页诊断。** 读「单品诊断报告」。用 `sycm item-report` 取数，再按指南写 `.analysis.json`，用 `item-report --analysis` 出网页和执行跟踪表。用 `alimama item-check` 核查同一宝贝的在投单元和同期花费。需要人群或竞品证据时，用 `dmp recipe` 执行已保存且口径可对齐的报表。
- **全店广告 ROI 与自然流量交叉复盘。** 读「广告 ROI」。对照 `sycm home-table` 的全店支付和访客与万相台分日花费、归因成交。自然流量用可明确识别的来源列，只比较数据齐全的日期。
- **退款异常与问题预警。** 读「退货归因」。用 `sycm home-table` 找异常日期，配合 `sycm refund-origin-analysis` 追溯原付款日和退款场景。用 `sycm problem-alarm` 复核实时缺货、高价限流和质量问题计数。

## 向运营汇报

- 先用一两句话回答问题，再给关键数字、日期和具体动作。按需附 Excel 或 HTML 文件路径。命令、JSON 和堆栈留给助手处理。
- 说明用的是 1、7 还是 15 天归因窗口。单日转化会继续回填。自然流量有 T-2 延迟，近期缺失或为零时等数据补齐。
- 区分已取得的数据、暂缺和推测。说清哪些场景没拿到，以及缺项会影响哪条判断。投产比衡量归因成交额与广告花费，实际盈利还要考虑毛利和退款。
- 花费排查只给人工复核和调整建议。遇到登录过期、账号变化或风控即时停止，告诉运营在哪个页面核对。达摩盘模板仅用于本人有权限的报表。
- 对外分享时，广告战报用 `report-html --mask`，单品报告用 `item-report --analysis <文件> --mask`。打开成品核对分析文字、标识和金额。原始 JSON、明细表、代号对照与浏览器请求留在本机。
