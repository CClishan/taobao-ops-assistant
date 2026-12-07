# 达摩盘常用报表

接入 AI 助手后，可以说「用达摩盘的会员画像模板，导出昨天的人群报表到 Excel」。工具通过已登录的 Chrome 读取有权限查看的报表。模板只需登记一次，之后可以换日期和条件。

## 连接

在 Chrome 登录达摩盘，然后运行 `scripts/dmp.sh doctor`。macOS 默认先尝试 Cookie 直连，未读到登录且已安装取数桥时改用插件。Windows 使用取数桥，安装见 `extension/README.md`。终端支持 `scripts/dmp.sh --mode cookies doctor` 或 `--mode extension doctor`，Windows 用 `scripts\dmp.cmd`。

## 把常用报表存成模板

请熟悉后台的一位同事在达摩盘打开报表，在 Chrome 开发者工具的 Network 中选中返回报表数据的查询，使用「Copy as cURL (bash)」。把内容保存成仅自己可访问的本地文件，再登记模板。原始复制内容可能含 Cookie，请别粘贴到聊天窗口或转发给他人。

```bash
scripts/dmp.sh from-curl ~/Downloads/dmp-report.curl --save-recipe 人群日报 --rows data.list
scripts/dmp.sh recipe list
scripts/dmp.sh recipe run 人群日报 --param startDate=2026-12-01 --param filters.endDate=2026-12-07 --xlsx 人群日报.xlsx
```

日期字段和 `data.list` 以实际报表为准。`--param` 可重复，它只更新模板里已有的查询参数或正文路径。`filters.endDate` 是正文里的嵌套字段。登录 Cookie 请求头会在登记时去除。模板文件在本机运行目录的 `dmp-recipes.json`，记录报表条件与列表路径，和正式导出的文件一样应留在本机。

- `recipe save 名称 --file <文件>` 也可登记。用 `recipe delete 名称` 删除本机模板。再次保存同名模板会覆盖原记录。
- `from-curl <文件>` 直接查询。`--print-cmd` 生成 bash 用法，适合 macOS、Linux 或 Windows Git Bash。`--save-recipe` 与 `--print-cmd` 都可在离线时使用。
- `--out` 保存完整 JSON，`--csv` 导出可在 Excel 打开的 UTF-8 BOM 明细，`--xlsx` 导出 Excel。列表定位错误时用 `--rows` 指定。例如 `--rows data.result.list`。

## 取数范围与常见问题

- 工具只访问达摩盘和达摩盘广告网关的 HTTPS 查询地址。写操作路径、非登记的插件 POST 和风控响应会被拦下。浏览器插件只接收已登记的页面、只读查询与表单。
- 插件提示「未登记」时，Mac 可以对确认只读的报表改用 Cookie 直连。Windows 可在达摩盘网页直接导出该报表。
- 模板跑不出数据时，先在网页确认账户和报表权限，再核对日期与其他筛选条件。登录过期时在同一个 Chrome 重新登录。请等平台恢复后再处理风控中断的任务。
