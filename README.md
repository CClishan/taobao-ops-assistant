# damopan-cli

达摩盘（`dmp.taobao.com`）**只读**数据抓取 CLI。

给 AI 代理或本地脚本一行命令复跑达摩盘后台接口，保存 JSON，或把列表响应转成 CSV。它不会新建、修改、删除、关注、投放任何对象。

---

## 这是什么

`damopan-cli` 参考 `rakei076/alimama-cli` 的本地认证方式：

- 从本机 Chrome 读取 `dmp.taobao.com` / `taobao.com` 登录态。
- 用 `curl_cffi` 模拟浏览器 TLS 指纹。
- 通过 DevTools 复制出来的真实请求复跑接口。
- 默认只访问 `dmp.taobao.com`。
- 默认拒绝疑似写接口。

它不维护一套固定报表命令。达摩盘前端和接口变化快，最稳的方式是：先在浏览器里操作目标报表，再把真实 XHR 请求交给 CLI 复跑。

---

## 安装

```bash
git clone https://github.com/YOUR_GITHUB_USER/damopan-cli.git
cd damopan-cli
chmod +x scripts/damopan.sh
```

推荐安装 `uv`，脚本会自动拉起依赖：

```bash
curl -LsSf https://astral.sh/uv/install.sh | sh
```

不用 `uv` 也可以：

```bash
python3 -m pip install -r requirements.txt
```

前置条件：本机 Chrome 已登录 `https://dmp.taobao.com`。

验证：

```bash
scripts/damopan.sh doctor
```

---

## 典型用法

### 1. 从 DevTools 复制请求并复跑

1. 打开达摩盘页面。
2. 打开 Chrome DevTools -> Network。
3. 操作你要分析的报表。
4. 找到返回 JSON 的 XHR / Fetch 请求。
5. 右键 Copy -> Copy as cURL。

保存原始 JSON：

```bash
pbpaste | scripts/damopan.sh from-curl --out response.json
```

转成 CSV：

```bash
pbpaste | scripts/damopan.sh from-curl --rows data.list --csv response.csv
```

只打印等价命令：

```bash
pbpaste | scripts/damopan.sh from-curl --print-cmd
```

### 2. 已知道接口路径时直接调用

```bash
scripts/damopan.sh api '/some/api/path?x=1' \
  --method POST \
  --body '{"page":1}' \
  --out data.json
```

输出 CSV：

```bash
scripts/damopan.sh api '/some/api/path?x=1' \
  --method POST \
  --body '{"page":1}' \
  --rows data.list \
  --csv data.csv
```

---

## 命令

| 命令 | 说明 |
|---|---|
| `doctor` | 检查 Chrome 登录态和达摩盘入口接口 |
| `api <path>` | 调用已知只读接口 |
| `from-curl [file]` | 从 DevTools 复制的 curl 复跑请求；不传文件则读 stdin |

通用输出参数：

| 参数 | 说明 |
|---|---|
| `--out file` | 保存原始 JSON / 文本 |
| `--csv file` | 把列表响应转成 CSV；`-` 表示 stdout |
| `--rows data.list` | 指定响应里的列表路径 |

---

## 安全边界

硬约束：

| 项 | 行为 |
|---|---|
| 域名限制 | 只允许访问 `dmp.taobao.com` |
| 写接口拦截 | 路径含 `add/create/modify/update/delete/save/remove/batch` 会拒绝 |
| 风控检测 | 响应含 `滑块 / 验证码 / 操作过于频繁 / 请重新登录 / 风控` 会停止 |
| Cookie 处理 | 不保存 Cookie 到文件；`from-curl` 会忽略复制命令里的 `Cookie` 头 |

注意：这是一个本地只读抓取工具，不是官方 API SDK。请只抓取你有权限查看的数据。

---

## 为什么没有固定报表命令

达摩盘前端入口会动态加载最新包；不同账号、行业、权限下字段和接口也可能不同。固定命令容易变成假稳定。

这个项目先保留最小核心：

```text
真实浏览器请求 -> CLI 复跑 -> JSON/CSV -> 你自己的分析流程
```

当某个接口在多个账号上确认稳定后，再加成固定子命令。

---

## 开发

```bash
scripts/damopan.sh self-check
python3 -m py_compile damopan_cli.py
```

发布前检查不要提交本地抓取结果：

```bash
git status --short
```

---

## License

MIT
