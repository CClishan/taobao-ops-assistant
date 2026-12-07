"""达摩盘连接与只读检查。"""
from __future__ import annotations

import re
from urllib.parse import unquote, urlsplit

from ...core.errors import ApiFailed, WriteBlocked
from ...core.platform import Platform

HOSTS = {"main": "https://dmp.taobao.com", "gateway": "https://dmp.advgateway.taobao.com"}
LOGIN = HOSTS["main"] + "/index_new.html#!/home-new/index"
GET_PREFIXES = {"main": ("/api_2/", "/cdn/version/"), "gateway": ("/api/",)}
WRITE = re.compile(
    r"(?:^|[/._;\-])(?i:add|create|modify|update|delete|del|save|remove|batch|submit|set|cancel|"
    r"bind|unbind|upload|pay|recharge|buy|start|stop|apply|edit|push|send|sync|copy|move|rename|generate|subscription)"
    r"(?=[A-Z0-9/._;\-]|$)"
)


def check_payload(client, payload, resp, label):
    if isinstance(payload, dict) and (payload.get("success") is False or payload.get("ok") is False):
        raise ApiFailed("达摩盘未接受这次查询。", endpoint=label, stage="平台返回",
                        hint="在达摩盘网页确认同一报表可打开，再核对请求参数。")


DMP = Platform(
    name="dmp", display="达摩盘", hosts=HOSTS,
    launch_url=HOSTS["main"] + "/robots.txt", login_page=LOGIN, referer=LOGIN,
    login_cookies=("cookie2", "unb"), cookie_domains=("taobao.com", "tmall.com", "alimama.com", "dmp.taobao.com"),
    session_cookie_domain=".taobao.com", expired_hints=(), env_prefix="DMP", write_re=WRITE,
    risk_words=("滑块", "验证码", "操作过于频繁", "请重新登录", "异常请求", "风控", "需要登录"),
    delay=(0.8, 1.6), allow_post=True, check_payload=check_payload, min_extension="0.9.1",
    bridge_form_hosts=(HOSTS["gateway"] + "/",),
    bridge_posts=(
        "/api_2/analysis/insight/tag/list", "/api_2/analysis/insight/feature", "/api_2/analysis/insight/coverage",
        re.compile(r"/api_2/analysis/tag/[0-9]+"),
        "/api/competition/analysis/base/control/ratio", "/api/competition/analysis/base/shop/indicator",
        "/api/competition/analysis/base/indicator", "/api/competition/analysis/flow/paid_free/structural",
        "/api/competition/analysis/flow/investor/structural", "/api/competition/analysis/flow/indicator",
        "/api/dmp/insight/tag/chart",
    ),
)


def validate_request(method: str, url: str) -> tuple[str, str]:
    if method not in ("GET", "POST"):
        raise WriteBlocked("达摩盘只允许 GET 或只读 POST。")
    if any(c.isspace() or ord(c) < 32 for c in url) or "\\" in url or "#" in url:
        raise ValueError("接口地址包含空白、反斜杠或片段，请复制报表的请求 URL。")
    parsed = urlsplit(url if url.startswith(("/", "https://")) else "/" + url)
    if parsed.netloc or parsed.scheme or url.startswith("//"):
        origin = f"{parsed.scheme}://{parsed.netloc}"
        host = next((k for k, base in HOSTS.items() if base == origin), None)
        if not host:
            raise WriteBlocked("接口只能位于达摩盘或达摩盘广告网关的 HTTPS 域名下。")
    else:
        if "://" in url:
            raise WriteBlocked("接口只能位于达摩盘或达摩盘广告网关的 HTTPS 域名下。")
        host = "main"
    path = parsed.path or "/"
    decoded = unquote(path, errors="strict")
    if "%" in decoded or "\\" in decoded or any(c.isspace() or ord(c) < 32 or c in "?#" for c in decoded):
        raise ValueError("接口路径包含不支持的转义字符。")
    if {".", ".."}.intersection(part.split(";", 1)[0] for part in decoded.split("/")) or WRITE.search(decoded):
        raise WriteBlocked("接口路径疑似包含写操作或跳转，已拒绝。")
    return host, path + ("?" + parsed.query if parsed.query else "")


def safe_headers(headers: dict[str, str]) -> dict[str, str]:
    allowed = {"accept", "accept-language", "content-type", "x-requested-with"}
    return {name.strip().lower(): value for name, value in headers.items() if name.strip().lower() in allowed}
