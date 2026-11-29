"""知识库 SSR 展示层：/wiki/*（FLPR-71，P0 影子验证，不切流）。

读取链路见 docs/知识库/wiki与知识库打通改造方案.md §5.7 / §5.8 / §5.9：
- 按完整 slug 从 kb_nodes 查已发布文档节点，content_md 经 markdown-it-py
  （tables / anchors / container `:::` / 站内链接改写）渲染成完整 HTML；
- head 的 canonical / OG / description / FAQPage JSON-LD 从 kb_nodes 生成，
  与 VitePress config.mts 的 transformHead 逐项对齐（不依赖 JS，供抓取）；
- GET /wiki/ 首页从导航树渲染；sitemap.xml 与 404 由后端生成；
- 页面级缓存 key = path + content_hash + index_version，热更新不重启。

本期只有一个知识库「默认知识库」：不出现 多库标识列 / 知识库切换 / 多库隔离抽象。
"""
import hashlib
import html
import json
import logging
import re
import threading
from collections import OrderedDict
from pathlib import Path
from typing import Optional

from fastapi import APIRouter, Depends, Request
from fastapi.responses import FileResponse, HTMLResponse, Response
from jinja2 import Environment, select_autoescape
from markupsafe import Markup
from markdown_it import MarkdownIt
from mdit_py_plugins.anchors import anchors_plugin
from mdit_py_plugins.container import container_plugin
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from .config import KB
from .database import KBDocument, KBNode, get_db

logger = logging.getLogger("uvicorn.error")

router = APIRouter(prefix="/wiki", tags=["wiki-ssr"])

# ── 与 VitePress config.mts 对齐的站点级常量 ───────────────────────
SITE_TITLE = "星穹旅驿 Wiki · 我的世界阵营生存服"
SITE_NAME = "星穹旅驿 我的世界阵营生存服"
SITE_DESCRIPTION = (
    "星穹旅驿 Wiki：我的世界 1.21 阵营服 / Java 基岩互通服务器文档，"
    "含进服指南、黎明誓约与暮夜同盟阵营玩法、1.21.11 生存服版本支持与服务器规则。"
)
# 迁移脚本（FLPR-72）对「无 frontmatter description」页面写入的兜底后缀，
# 与 kb_migrate.py 的 DESCRIPTION_FALLBACK 逐字一致；SSR 需识别它并还原成
# VitePress transformHead 实际使用的站点全局描述（见 _page_description）。
_DESCRIPTION_FALLBACK_SUFFIX = (
    "：星穹旅驿我的世界 1.21 阵营服文档，包含 Java / 基岩互通进服指南、"
    "黎明誓约与暮夜同盟阵营玩法、1.21.11 生存服版本支持与服务器规则。"
)
OG_IMAGE = "https://xqly.xt91tv.shop/og-cover.png"
# 主题令牌 localStorage 键（与主站 / 旧 VitePress Wiki 同款，首屏同步写入）
THEME_STORAGE_KEY = "XQ_theme_vars_v2"
# SSR 前端资源（mermaid / katex / highlight.js）：随镜像 COPY，经 /wiki/assets/ 对外
ASSET_ROOT = Path(__file__).resolve().parent / "wiki_assets"

MAX_DEPTH = 5          # 递归 CTE 深度上限（§5.3 / §7 风险表）
CACHE_MAX_ENTRIES = 256
PAGE_CACHE: OrderedDict[str, str] = OrderedDict()
_CACHE_LOCK = threading.Lock()


# ── Markdown 渲染管线 ──────────────────────────────────────────────


def _slugify(text: str) -> str:
    slug = re.sub(r"[^\w\u4e00-\u9fff\- ]+", "", (text or "").strip().lower())
    slug = re.sub(r"\s+", "-", slug)
    return slug or "section"


def _container_render(name: str):
    """container_plugin 的自定义渲染：`::: tip 提示` → 带标题的 custom-block。"""

    def render(self, tokens, idx, options, env):
        token = tokens[idx]
        if token.nesting == 1:
            token.attrJoin("class", name)
            token.attrJoin("class", "custom-block")
            params = (token.info or "").strip()
            if params.startswith(name):
                params = params[len(name):].strip()
            cls = html.escape(token.attrGet("class") or "", quote=True)
            if params:
                return (
                    f'<div class="{cls}">'
                    f'<p class="custom-block-title">{html.escape(params)}</p>'
                )
            return f'<div class="{cls}">'
        return self.renderToken(tokens, idx, options, env)

    return render


_md = MarkdownIt("default", {"html": True}).enable("table")
_md.use(anchors_plugin, min_level=1, max_level=6, permalink=True, permalinkSymbol="#")
for _container_name in ("tip", "warning", "danger", "details", "info"):
    _md.use(container_plugin, _container_name)
    _md.add_render_rule(
        f"container_{_container_name}_open", _container_render(_container_name)
    )


def _link_open(tokens, idx, options, env):
    """站内链接 `/xxx/` → `/wiki/xxx/`（对齐旧 VitePress base: '/wiki'）。

    图片 `/doc-image/*` 与 API / 外链不动；`//` 协议相对链接也不动。
    """
    token = tokens[idx]
    href = token.attrGet("href") or ""
    if href.startswith("/") and not href.startswith("//"):
        if not href.startswith(("/wiki/", "/doc-image/", "/api/", "/favicon", "/og-cover")):
            token.attrSet("href", "/wiki" + href)
    return _md.renderer.renderToken(tokens, idx, options, env)


_md.renderer.rules["link_open"] = _link_open


# 代码块卡片头（与社区文章页 frontend/src/utils/markdown.js 同款）：
# 语言标签 + 复制按钮。复制按钮无模板事件，靠脚本事件委托（见模板内 script）。
_COPY_ICON = (
    '<svg class="icon-copy" width="14" height="14" viewBox="0 0 24 24" fill="none" '
    'stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">'
    '<rect x="9" y="9" width="13" height="13" rx="2" ry="2"></rect>'
    '<path d="M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1"></path></svg>'
)
_CHECK_ICON = (
    '<svg class="icon-check" width="14" height="14" viewBox="0 0 24 24" fill="none" '
    'stroke="currentColor" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">'
    '<polyline points="20 6 9 17 4 12"></polyline></svg>'
)


def _fence_render(tokens, idx, options, env):
    """围栏代码块 → 与社区一致的卡片（语言头 + 复制按钮）；mermaid 单独交给前端渲染。"""
    token = tokens[idx]
    info = (token.info or "").strip().split()
    lang = info[0] if info else ""
    code = token.content
    if lang.lower() == "mermaid":
        # 前端 mermaid.run() 读取 <pre class="mermaid"> 的文本内容渲染 SVG
        return f'<pre class="mermaid">{html.escape(code)}</pre>'
    label = html.escape(lang or "text", quote=True)
    escaped = html.escape(code)
    return (
        '<div class="code-block">'
        '<div class="code-header">'
        f'<span class="code-lang">{label}</span>'
        '<button type="button" class="code-copy" aria-label="复制代码">'
        f'{_COPY_ICON}{_CHECK_ICON}</button>'
        "</div>"
        f'<pre><code class="language-{label}">{escaped}</code></pre>'
        "</div>"
    )


_md.renderer.rules["fence"] = _fence_render


def _strip_frontmatter(text: str) -> str:
    """去掉 YAML frontmatter（content_md 通常已清洗，这里做防御性兜底）。"""
    if not text.startswith("---"):
        return text
    lines = text.splitlines(keepends=True)
    if not lines or lines[0].strip() != "---":
        return text
    for i in range(1, len(lines)):
        if lines[i].strip() in ("---", "..."):
            return "".join(lines[i + 1:]).lstrip("\n")
    return text


def _render_markdown(content_md: str) -> tuple[str, list[dict]]:
    """返回 (html, toc)；toc 项形如 {level,title,anchor}。"""
    source = _strip_frontmatter(content_md or "")
    env: dict = {}
    tokens = _md.parse(source, env)
    toc: list[dict] = []
    for i, token in enumerate(tokens):
        if token.type != "heading_open":
            continue
        inline = tokens[i + 1] if i + 1 < len(tokens) else None
        raw_title = inline.content if inline and inline.type == "inline" else ""
        title = re.sub(r"<[^>]+>", "", raw_title).strip()
        anchor = token.attrGet("id") or _slugify(title)
        toc.append({"level": int(token.tag[1]), "title": title, "anchor": anchor})
    return _md.renderer.render(tokens, _md.options, env), toc


# ── head 生成（与 config.mts transformHead 对齐） ──────────────────

_THEME_SCRIPT = (
    "<script>(function(){try{var v=localStorage.getItem('" + THEME_STORAGE_KEY +
    "');if(!v)return;var s=JSON.parse(v);var r=document.documentElement;"
    "for(var k in s){if(Object.prototype.hasOwnProperty.call(s,k))"
    "r.style.setProperty(k,s[k]);}}catch(e){}})();</script>"
)

# 三态主题（system / light / dark）：键与主站 theme.js 的 MODE_KEY 保持一致，
# SSR 与主站共享同一份模式选择；旧 wiki-theme 仅作迁移兜底读取。模式解析到
# <html class="dark">，CSS 变量即时切换，切主题无需刷新、也不影响 canonical/OG。
THEME_MODE_KEY = "XQ_theme_mode"
_LEGACY_THEME_MODE_KEY = "wiki-theme"

# 首屏同步应用，避免深色用户刷新闪白；colorScheme 让原生控件一起跟随。
_THEME_MODE_SCRIPT = (
    "<script>(function(){try{var r=document.documentElement,"
    "m=localStorage.getItem('" + THEME_MODE_KEY + "')||localStorage.getItem('"
    + _LEGACY_THEME_MODE_KEY + "');"
    "m=(m==='light'||m==='dark'||m==='system')?m:'system';"
    "var d=(m==='dark')||(m==='system'&&window.matchMedia&&"
    "window.matchMedia('(prefers-color-scheme: dark)').matches);"
    "r.classList.toggle('dark',d);r.style.colorScheme=d?'dark':'light';"
    "}catch(e){}})();</script>"
)

_WEBSITE_JSON_LD = json.dumps(
    {
        "@context": "https://schema.org",
        "@type": "WebSite",
        "name": "星穹旅驿 我的世界阵营生存服",
        "alternateName": "星穹旅驿Wiki",
        "url": "https://xqly.xt91tv.shop/",
        "inLanguage": "zh-CN",
        "description": "我的世界 1.21 阵营服：Java / 基岩互通的 MC 双端互通服，黎明誓约与暮夜同盟阵营对抗，1.21.11 生存服。",
        "potentialAction": {
            "@type": "SearchAction",
            "target": {
                "@type": "EntryPoint",
                "urlTemplate": "https://xqly.xt91tv.shop/forum?q={search_term_string}",
            },
            "query-input": "required name=search_term_string",
        },
    },
    ensure_ascii=False,
    separators=(",", ":"),
)


def _page_url(slug: str) -> str:
    """canonical / sitemap 用的绝对 URL。"""
    return f"{KB.site_url}/wiki/{slug.strip('/')}/" if slug.strip("/") else f"{KB.site_url}/wiki/"


def _wiki_path(slug: str) -> str:
    """站内导航链接：与 VitePress base '/wiki' 一致，跨端分享可用。"""
    clean = (slug or "").strip("/")
    return f"/wiki/{clean}/" if clean else "/wiki/"


def _page_description(title: str, description: str) -> str:
    """与 config.mts transformHead 的 pageDescription 对齐（FLPR-74 / DEFECT-02）。

    VitePress 对「页面未写 frontmatter description」取站点全局描述
    （config.mts 的 description，即本模块 SITE_DESCRIPTION）；而 FLPR-72 迁移
    把这类页面的兜底文案 f"{H1}{DESCRIPTION_FALLBACK}" 写进了 kb_nodes.description。
    这里识别并还原该兜底文案，保证 SSR 与 VitePress 逐字一致；有真实
    frontmatter description 的页面则原样透传（含热更新写入的描述）。
    """
    if not description or description in (SITE_TITLE, SITE_DESCRIPTION):
        return SITE_DESCRIPTION
    if description.endswith(_DESCRIPTION_FALLBACK_SUFFIX):
        return SITE_DESCRIPTION
    return description


def _page_og_title(title: str) -> str:
    """og:title 取页面 H1/frontmatter title（而非侧边栏展示名），与
    config.mts transformHead 的 plainTitle 口径对齐（FLPR-74 / DEFECT-01）。"""
    plain = title
    if plain.endswith(SITE_TITLE):
        plain = plain[: -len(SITE_TITLE)].rstrip(" |")
    return f"{plain} | {SITE_NAME}" if plain else SITE_NAME


def _faq_json_ld(raw: Optional[str]) -> str:
    """faq_json 存的是 JSON-LD 字符串；非法内容直接忽略，不打断页面。"""
    if not raw:
        return ""
    try:
        obj = json.loads(raw)
    except (ValueError, TypeError):
        return ""
    if not isinstance(obj, dict) or obj.get("@type") != "FAQPage":
        return ""
    return json.dumps(obj, ensure_ascii=False, separators=(",", ":"))


# ── Jinja2 模板 ───────────────────────────────────────────────────

PAGE_TEMPLATE = """<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{{ title }}</title>
<link rel="stylesheet" href="/wiki/assets/katex/katex.min.css">
<meta name="description" content="{{ description }}">
<link rel="canonical" href="{{ canonical }}">
<meta property="og:type" content="website">
<meta property="og:site_name" content="星穹旅驿 我的世界阵营生存服">
<meta property="og:title" content="{{ ogTitle }}">
<meta property="og:description" content="{{ description }}">
<meta property="og:url" content="{{ canonical }}">
<meta property="og:image" content="{{ ogImage }}">
<meta property="og:image:width" content="1200">
<meta property="og:image:height" content="630">
<meta name="twitter:card" content="summary_large_image">
<meta name="twitter:title" content="{{ ogTitle }}">
<meta name="twitter:description" content="{{ description }}">
<meta name="twitter:image" content="{{ ogImage }}">
<script type="application/ld+json">{{ websiteLd }}</script>
{% if faqLd %}<script type="application/ld+json">{{ faqLd }}</script>
{% endif %}{{ themeScript }}{{ themeModeScript }}
<style>
:root{--vp-c-brand-1:var(--brand-lt,#4caf50);--vp-c-brand-2:var(--brand-lt-hover,#43a047);--vp-c-brand-3:var(--brand-lt-active,#388e3c);--vp-c-brand-soft:var(--brand-lt-tint,#e8f5e9)}
html.dark{--vp-c-brand-1:var(--brand-dk,#66bb6a);--vp-c-brand-2:var(--brand-dk-hover,#7bc87f);--vp-c-brand-3:var(--brand-dk-active,#55a55a);--vp-c-brand-soft:var(--brand-dk-tint,rgba(102,187,106,.16))}
:root{--vp-c-bg:#fff;--vp-c-bg-alt:#f6f6f6;--vp-c-text-1:#213547;--vp-c-text-2:#476582;--vp-c-divider:#e2e2e2;--vp-c-border:#d0d7de;--vp-c-warning:#a86b00;--vp-c-warning-soft:rgba(230,167,0,.12);--vp-c-danger:#cf222e;--vp-c-danger-soft:rgba(230,70,70,.12)}
html.dark{--vp-c-bg:#1b1b1f;--vp-c-bg-alt:#252529;--vp-c-text-1:#e6e6e6;--vp-c-text-2:#b0b0b0;--vp-c-divider:#3a3a3f;--vp-c-border:#3a3a3f;--vp-c-warning:#f0b429;--vp-c-warning-soft:rgba(240,180,41,.18);--vp-c-danger:#f87171;--vp-c-danger-soft:rgba(248,113,113,.16)}
*{box-sizing:border-box}
body{margin:0;background:var(--vp-c-bg);color:var(--vp-c-text-1);font-family:system-ui,-apple-system,"Segoe UI",Roboto,"Microsoft YaHei",sans-serif;line-height:1.6}
a{color:var(--vp-c-brand-1);text-decoration:none}
a:hover{text-decoration:underline}
.topbar{display:flex;align-items:center;gap:16px;padding:10px 20px;border-bottom:1px solid var(--vp-c-divider);background:var(--vp-c-bg-alt);position:sticky;top:0;z-index:20}
.topbar .brand{font-weight:700;color:var(--vp-c-text-1);white-space:nowrap}
.topnav{display:flex;gap:16px;align-items:center;margin-left:auto;flex-wrap:wrap;position:relative}
.topnav .more-menu{display:none}
.topnav .more-menu>summary{list-style:none;cursor:pointer;display:flex;align-items:center;min-height:36px;padding:0 4px;color:var(--vp-c-text-2)}
.topnav .more-menu>summary::-webkit-details-marker{display:none}
.topnav .more-list{position:absolute;right:0;top:100%;z-index:30;display:flex;flex-direction:column;min-width:180px;padding:6px;background:var(--vp-c-bg);border:1px solid var(--vp-c-divider);border-radius:8px;box-shadow:0 6px 20px rgba(0,0,0,.12)}
.topnav .more-list a{padding:8px 10px;border-radius:6px;color:var(--vp-c-text-2);white-space:nowrap}
.topnav .more-list a:hover{background:var(--vp-c-bg-alt);text-decoration:none}
/* 站内搜索（复用 /api/kb/search 的 FTS5 同索引）：PC 弹窗 / 移动全屏 */
.search-trigger{display:inline-flex;align-items:center;gap:6px;border:0;background:transparent;color:var(--vp-c-text-2);font-size:14px;cursor:pointer;padding:6px 8px;border-radius:6px}
.search-trigger:hover{color:var(--vp-c-brand-1);background:var(--vp-c-brand-soft)}
.search-trigger svg{width:17px;height:17px;flex:none}
.search-overlay{position:fixed;inset:0;z-index:60;background:rgba(0,0,0,.45);display:flex;align-items:flex-start;justify-content:center;padding:12vh 16px 16px}
.search-overlay[hidden]{display:none}
.search-dialog{width:min(680px,100%);max-height:76vh;display:flex;flex-direction:column;background:var(--vp-c-bg);border:1px solid var(--vp-c-divider);border-radius:12px;box-shadow:0 16px 48px rgba(0,0,0,.3);overflow:hidden}
.search-dialog-head{display:flex;align-items:center;justify-content:space-between;padding:16px 18px 10px}
.search-dialog-head strong{font-size:16px;color:var(--vp-c-brand-1)}
.search-dialog-close{border:0;background:transparent;color:var(--vp-c-text-2);font-size:22px;line-height:1;cursor:pointer;padding:2px 6px}
.search-dialog-close:hover{color:var(--vp-c-text-1)}
.search-dialog-body{padding:0 18px 18px;min-height:0;display:flex;flex-direction:column}
.search-dialog-body input{width:100%;padding:10px 14px;border:1px solid var(--vp-c-border);border-radius:8px;background:var(--vp-c-bg);color:var(--vp-c-text-1);font-size:15px;outline:none}
.search-dialog-body input:focus{border-color:var(--vp-c-brand-1);box-shadow:0 0 0 2px var(--vp-c-brand-soft)}
.search-dialog-body input::placeholder{color:var(--vp-c-text-2)}
.search-results{margin-top:14px;padding-top:12px;border-top:1px dashed var(--vp-c-divider);min-height:0;overflow-y:auto;overscroll-behavior:contain}
.search-results[hidden]{display:none}
.search-item{display:block;padding:10px 4px;border-bottom:1px solid var(--vp-c-divider);color:var(--vp-c-text-1)}
.search-item:last-child{border-bottom:0}
.search-item:hover,.search-item:focus{background:var(--vp-c-brand-soft);text-decoration:none}
.search-item-title{font-weight:600;color:var(--vp-c-brand-1)}
.search-item-heading{font-size:12px;color:var(--vp-c-text-2);margin-left:6px}
.search-item-snippet{display:block;font-size:13px;color:var(--vp-c-text-2);line-height:1.5;margin-top:3px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.search-status{padding:14px 4px;text-align:center;color:var(--vp-c-text-2);font-size:13px}
/* 关键字高亮：结果内黄色强调；跳转后正文命中内容绿色高亮 3s */
.search-hit{background:var(--vp-c-brand-soft);color:var(--vp-c-brand-1);border-radius:2px;padding:0 2px;font-weight:600}
.search-flash{background:var(--vp-c-brand-soft);color:var(--vp-c-text-1);border-radius:3px;padding:1px 2px;box-shadow:0 0 0 2px var(--vp-c-brand-soft)}
.theme-btn,.menu-btn{border:1px solid var(--vp-c-border);background:transparent;color:var(--vp-c-text-1);border-radius:6px;min-width:40px;min-height:40px;cursor:pointer}
.layout{display:grid;grid-template-columns:260px minmax(0,1fr) 220px;gap:24px;max-width:1280px;margin:0 auto;padding:24px}
.sidebar{border-right:1px solid var(--vp-c-divider);padding-right:12px;align-self:start;position:sticky;top:80px;max-height:calc(100vh - 104px);overflow-y:auto;overscroll-behavior:contain}
.tree-tools{display:flex;gap:6px;margin:0 0 8px}
.tree-tools button{flex:1;border:1px solid var(--vp-c-border);background:transparent;color:var(--vp-c-text-2);border-radius:5px;padding:4px 6px;font-size:12px;cursor:pointer}
.tree-tools button:hover{color:var(--vp-c-brand-1);border-color:var(--vp-c-brand-1)}
.nav-list{list-style:none;margin:0;padding-left:14px}
.sidebar>.nav-list{padding-left:0}
.nav-list summary{cursor:pointer;font-weight:600;padding:4px 0;color:var(--vp-c-text-1);list-style:none}
.nav-list summary::-webkit-details-marker{display:none}
.nav-list summary::before{content:'▾';display:inline-block;margin-right:5px;color:var(--vp-c-text-2);font-size:11px;transition:transform .15s}
.nav-list details:not([open])>summary::before{transform:rotate(-90deg)}
.nav-list li{margin:4px 0}
.nav-list a{display:block;padding:4px 6px;border-radius:6px;color:var(--vp-c-text-2);overflow-wrap:anywhere}
.nav-list a.active{background:var(--vp-c-brand-soft);color:var(--vp-c-brand-1)}
.main{min-width:0}
.content{overflow-wrap:anywhere}
.content img{max-width:100%;height:auto}
.content pre{overflow-x:auto;background:var(--vp-c-bg-alt);padding:12px;border-radius:8px}
.content table{display:block;max-width:100%;overflow-x:auto;border-collapse:collapse}
.content th,.content td{border:1px solid var(--vp-c-border);padding:6px 10px}
.content .header-anchor{opacity:.45;margin-left:.3em}
/* 锚点跳转留出 sticky topbar + 悬浮目录的空间，标题不被遮挡 */
.content :is(h1,h2,h3,h4,h5,h6){scroll-margin-top:120px}
/* 代码块卡片（与社区文章页同款：语言头 + 复制按钮）*/
.content .code-block{margin:15px 0;border:1px solid var(--vp-c-border);border-radius:8px;overflow:hidden;background:var(--vp-c-bg-alt)}
.content .code-header{display:flex;justify-content:space-between;align-items:center;padding:6px 12px;background:var(--vp-c-bg-alt);border-bottom:1px solid var(--vp-c-border)}
.content .code-lang{font-size:12px;font-weight:600;color:var(--vp-c-text-2);letter-spacing:.4px;text-transform:uppercase}
.content .code-copy{display:inline-flex;align-items:center;justify-content:center;width:28px;height:28px;color:var(--vp-c-text-2);background:transparent;border:1px solid var(--vp-c-border);border-radius:5px;cursor:pointer;transition:background-color .2s,color .2s}
.content .code-copy:hover{background:var(--vp-c-brand-soft);color:var(--vp-c-brand-1)}
.content .code-copy .icon-check{display:none}
.content .code-copy.copied{color:var(--vp-c-brand-1);background:var(--vp-c-brand-soft)}
.content .code-copy.copied .icon-copy{display:none}
.content .code-copy.copied .icon-check{display:block}
.content .code-block pre{margin:0;padding:12px 14px;background:transparent;border-radius:0;overflow-x:auto}
.content .code-block code{font-family:ui-monospace,SFMono-Regular,Consolas,"Liberation Mono",monospace;font-size:13.5px;line-height:1.55;background:none}
/* hljs 语法着色：亮/暗两套色值走 CSS 变量，随 html.dark 即时切换 */
:root{--hljs-keyword:#d73a49;--hljs-title:#6f42c1;--hljs-attr:#005cc5;--hljs-string:#032f62;--hljs-built:#e36209;--hljs-comment:#6a737d;--hljs-name:#22863a;--hljs-number:#005cc5;--hljs-section:#005cc5;--hljs-addition:#22863a;--hljs-deletion:#b31d28}
html.dark{--hljs-keyword:#ff7b72;--hljs-title:#d2a8ff;--hljs-attr:#79c0ff;--hljs-string:#a5d6ff;--hljs-built:#ffa657;--hljs-comment:#8b949e;--hljs-name:#7ee787;--hljs-number:#79c0ff;--hljs-section:#79c0ff;--hljs-addition:#7ee787;--hljs-deletion:#ff7b72}
.hljs-keyword,.hljs-doctag,.hljs-template-tag,.hljs-template-variable,.hljs-type,.hljs-variable.language_{color:var(--hljs-keyword)}
.hljs-title,.hljs-title.class_,.hljs-title.class_.inherited__,.hljs-title.function_{color:var(--hljs-title)}
.hljs-attr,.hljs-attribute,.hljs-literal,.hljs-meta,.hljs-number,.hljs-operator,.hljs-variable,.hljs-selector-attr,.hljs-selector-class,.hljs-selector-id{color:var(--hljs-attr)}
.hljs-regexp,.hljs-string,.hljs-meta .hljs-string{color:var(--hljs-string)}
.hljs-built_in,.hljs-symbol{color:var(--hljs-built)}
.hljs-comment,.hljs-code,.hljs-formula,.hljs-subst{color:var(--hljs-comment)}
.hljs-name,.hljs-quote,.hljs-selector-tag,.hljs-selector-pseudo{color:var(--hljs-name)}
.hljs-section{color:var(--hljs-section);font-weight:700}
.hljs-bullet{color:var(--hljs-comment)}
.hljs-emphasis{font-style:italic}
.hljs-strong{font-weight:700}
.hljs-addition{color:var(--hljs-addition);background:transparent}
.hljs-deletion{color:var(--hljs-deletion);background:transparent}
/* mermaid 图：渲染后 svg 居中，暗色下反色由 mermaid 主题控制 */
.content pre.mermaid{background:transparent;border:none;padding:8px 0;text-align:center;overflow-x:auto}
.content .mermaid svg{max-width:100%;height:auto}
/* KaTeX 公式：块级公式允许横向滚动，避免窄屏溢出 */
.content .katex-display{overflow-x:auto;overflow-y:hidden;padding:4px 0}
.custom-block{border-left:4px solid var(--vp-c-brand-1);background:var(--vp-c-brand-soft);padding:8px 14px;border-radius:6px;margin:12px 0}
.custom-block.warning{border-color:var(--vp-c-warning);background:var(--vp-c-warning-soft)}
.custom-block.danger{border-color:var(--vp-c-danger);background:var(--vp-c-danger-soft)}
.custom-block-title{font-weight:700;margin:0 0 4px}
/* 目录排版：PC 与移动共用同一套（灰字、无圆点、子级竖线缩进），不做两套观感 */
.toc,.toc-mobile{font-size:14px}
.toc{border-left:1px solid var(--vp-c-divider);padding-left:12px;align-self:start;position:sticky;top:80px}
.toc-title{font-weight:700;margin-bottom:6px}
.toc details>summary{cursor:pointer;list-style:none;font-weight:700;color:var(--vp-c-text-1);margin-bottom:6px}
.toc details>summary::-webkit-details-marker{display:none}
.toc details>summary::before{content:'▾';display:inline-block;margin-right:6px;color:var(--vp-c-text-2);transition:transform .15s}
.toc details:not([open])>summary::before{transform:rotate(-90deg)}
.toc ul,.toc-mobile ul{list-style:none;margin:0;padding-left:0}
.toc ul ul,.toc-mobile ul ul{padding-left:12px;border-left:1px solid var(--vp-c-divider);margin-left:4px}
.toc li,.toc-mobile li{margin:4px 0}
.toc a,.toc-mobile a{color:var(--vp-c-text-2)}
.toc a:hover,.toc-mobile a:hover{color:var(--vp-c-brand-1)}
.toc-mobile{display:none}
.drawer-mask{display:none}
footer{border-top:1px solid var(--vp-c-divider);padding:16px 20px;text-align:center;color:var(--vp-c-text-2);font-size:13px}
@media (max-width:768px){
  .layout{grid-template-columns:1fr;padding:16px}
  .sidebar{position:fixed;left:0;top:0;bottom:0;width:85vw;max-width:320px;background:var(--vp-c-bg);z-index:40;transform:translateX(-100%);transition:transform .2s;overflow-y:auto;padding:56px 16px 16px;border-right:1px solid var(--vp-c-divider)}
  .sidebar.open{transform:translateX(0)}
  .drawer-mask.open{display:block;position:fixed;inset:0;background:rgba(0,0,0,.35);z-index:30}
  .menu-btn{display:block}
  .toc{display:none}
  /* 悬浮目录：沿用 PC 面板排版，收起态仅一条细栏，展开才占高度 */
  .toc-mobile{display:block;position:sticky;top:61px;z-index:15;margin:0 0 14px;padding:0;border:1px solid var(--vp-c-divider);border-radius:8px;background:var(--vp-c-bg);overflow:hidden}
  .toc-mobile>summary{list-style:none;cursor:pointer;display:flex;align-items:center;gap:6px;min-height:44px;padding:8px 12px;font-weight:700;color:var(--vp-c-text-1)}
  .toc-mobile>summary::-webkit-details-marker{display:none}
  .toc-mobile>summary::before{content:'☰';color:var(--vp-c-brand-1);font-size:13px}
  .toc-mobile>summary::after{content:'▾';margin-left:auto;color:var(--vp-c-text-2);font-size:11px;transition:transform .15s}
  .toc-mobile:not([open])>summary::after{transform:rotate(-90deg)}
  .toc-mobile[open]>ul{max-height:min(48vh,360px);overflow-y:auto;-webkit-overflow-scrolling:touch;padding:2px 12px 10px;border-top:1px solid var(--vp-c-divider)}
  .nav-list a,.nav-list summary{display:flex;align-items:center;min-height:40px}
  .topnav .nav-item{display:none}
  .topnav .more-menu{display:block}
  .topbar{gap:8px}
  .topbar .brand{font-size:15px}
  .search-trigger span{display:none}
  .search-trigger{padding:8px}
  /* 移动端搜索全屏 */
  .search-overlay{padding:0}
  .search-dialog{width:100%;max-height:100vh;height:100vh;border:0;border-radius:0;box-shadow:none}
  .search-dialog-body input{font-size:16px}
}
@media (min-width:769px){.menu-btn{display:none}}
@media (max-width:480px){
  .topbar{padding:8px 12px;gap:8px}
  .layout{padding:12px}
  .menu-btn,.theme-btn{min-width:44px;min-height:44px}
  .topnav .more-menu>summary{min-height:44px;padding:0 10px}
  .topnav .more-list{right:-8px;min-width:200px}
  .topnav .more-list a{display:flex;align-items:center;min-height:44px;padding:0 12px}
  .sidebar{padding-top:64px}
  .nav-list a,.nav-list summary{min-height:44px}
  .toc-mobile>summary{min-height:44px}
}
</style>
</head>
<body>
<header class="topbar">
<button class="menu-btn" type="button" aria-label="目录" onclick="toggleDrawer()">☰</button>
<a class="brand" href="/wiki/">星穹旅驿 Wiki</a>
<button class="search-trigger" type="button" aria-label="站内搜索" onclick="wikiSearchOpen()"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="11" cy="11" r="7"></circle><path d="m20 20-3.5-3.5"></path></svg><span>搜索</span></button>
<nav class="topnav">
<a class="nav-item" href="/wiki/">主页</a>
<a class="nav-item" href="https://minekuai.com/index/register?inviteCode=lwpnw2K" target="_blank" rel="noopener">麦块联机</a>
<a class="nav-item" href="/">返回官网</a>
<details class="more-menu"><summary>更多</summary><div class="more-list">
<a href="/wiki/">主页</a>
<a href="https://minekuai.com/index/register?inviteCode=lwpnw2K" target="_blank" rel="noopener">麦块联机</a>
<a href="/">返回官网</a>
</div></details>
</nav>
<button class="theme-btn" type="button" aria-label="切换主题" onclick="cycleTheme()">◐</button>
</header>
<div class="search-overlay" id="searchOverlay" hidden onclick="if(event.target===this)wikiSearchClose()">
<div class="search-dialog" role="dialog" aria-modal="true" aria-label="站内搜索">
<div class="search-dialog-head"><strong>本地搜索</strong><button class="search-dialog-close" type="button" aria-label="关闭搜索" onclick="wikiSearchClose()">×</button></div>
<div class="search-dialog-body">
<input type="search" id="wikiSearch" placeholder="搜索文档…" autocomplete="off" aria-label="站内搜索" oninput="wikiSearchInput()" onkeydown="wikiSearchKey(event)">
<div class="search-results" id="searchResults" hidden></div>
</div>
</div>
</div>
<div class="layout">
<aside class="sidebar" id="sidebar"><div class="tree-tools"><button type="button" onclick="toggleTree(false)">全部折叠</button><button type="button" onclick="toggleTree(true)">全部展开</button></div>{{ navHtml }}</aside>
<div class="drawer-mask" id="drawerMask" onclick="toggleDrawer()"></div>
<main class="main">
{{ tocMobileHtml }}
<article class="content">{{ body }}</article>
</main>
<aside class="toc">{{ tocHtml }}</aside>
</div>
<footer>联系邮箱: <a href="mailto:3896301937@qq.com">3896301937@qq.com</a><br>© 2025-2026 星穹旅驿 Minecraft 服务器 | 本服务器与Mojang及Microsoft无关</footer>
<script src="/wiki/assets/highlight/highlight.min.js"></script>
<script src="/wiki/assets/katex/katex.min.js"></script>
<script src="/wiki/assets/katex/auto-render.min.js"></script>
<script src="/wiki/assets/mermaid/mermaid.min.js"></script>
<script>
var THEME_MODE_KEY='{{ themeModeKey }}';
var THEME_LABEL={system:'跟随系统',light:'浅色',dark:'深色'};
var THEME_ICON={system:'◐',light:'☀',dark:'☾'};
function getThemeMode(){try{var m=localStorage.getItem(THEME_MODE_KEY)||localStorage.getItem('wiki-theme');return (m==='light'||m==='dark'||m==='system')?m:'system';}catch(e){return 'system';}}
function applyTheme(){var m=getThemeMode();var d=(m==='dark')||(m==='system'&&window.matchMedia&&window.matchMedia('(prefers-color-scheme: dark)').matches);var r=document.documentElement;r.classList.toggle('dark',d);r.style.colorScheme=d?'dark':'light';var b=document.querySelector('.theme-btn');if(b){b.title='主题：'+THEME_LABEL[m]+'（点击切换）';b.setAttribute('aria-label',b.title);b.textContent=THEME_ICON[m];}}
function cycleTheme(){var order=['system','light','dark'];var next=order[(order.indexOf(getThemeMode())+1)%3];try{localStorage.setItem(THEME_MODE_KEY,next);}catch(e){}applyTheme();}
function closeDrawer(){document.getElementById('sidebar').classList.remove('open');document.getElementById('drawerMask').classList.remove('open');}
function toggleDrawer(){var s=document.getElementById('sidebar');if(s.classList.contains('open')){closeDrawer();}else{s.classList.add('open');document.getElementById('drawerMask').classList.add('open');}}
function toggleTree(open){document.querySelectorAll('.sidebar details').forEach(function(d){d.open=open;});}
/* ── 站内搜索：复用 /api/kb/search（与客服同 FTS5 索引）── */
var WIKI_SEARCH_DEBOUNCE=null, WIKI_SEARCH_ABORT=null;
function wikiSearchOpen(){var o=document.getElementById('searchOverlay');if(!o)return;o.hidden=false;var i=document.getElementById('wikiSearch');if(i){i.value='';i.focus();}var r=document.getElementById('searchResults');if(r){r.hidden=true;r.innerHTML='';}}
function wikiSearchClose(){var o=document.getElementById('searchOverlay');if(o)o.hidden=true;if(WIKI_SEARCH_ABORT)WIKI_SEARCH_ABORT.abort();var r=document.getElementById('searchResults');if(r){r.hidden=true;r.innerHTML='';}}
function wikiSearchClear(){var i=document.getElementById('wikiSearch');if(i){i.value='';i.focus();}var r=document.getElementById('searchResults');if(r){r.hidden=true;r.innerHTML='';}}
function wikiSearchKey(e){if(e.key==='Escape'){e.preventDefault();wikiSearchClose();}else if(e.key==='Enter'){e.preventDefault();var first=document.querySelector('#searchResults .search-item');if(first)window.location.href=first.getAttribute('href');}else{clearTimeout(WIKI_SEARCH_DEBOUNCE);WIKI_SEARCH_DEBOUNCE=setTimeout(wikiSearchInput,220);}}
function wikiSearchInput(){clearTimeout(WIKI_SEARCH_DEBOUNCE);var q=(document.getElementById('wikiSearch').value||'').trim();var r=document.getElementById('searchResults');if(!q){r.hidden=true;r.innerHTML='';return;}WIKI_SEARCH_DEBOUNCE=setTimeout(function(){wikiSearchRun(q);},220);}
function wikiSearchRun(q){
  var r=document.getElementById('searchResults');if(!r)return;
  if(WIKI_SEARCH_ABORT)WIKI_SEARCH_ABORT.abort();
  WIKI_SEARCH_ABORT=new AbortController();
  r.hidden=false;r.innerHTML='<div class="search-status">搜索中…</div>';
  fetch('/api/kb/search?q='+encodeURIComponent(q)+'&limit=10',{signal:WIKI_SEARCH_ABORT.signal})
    .then(function(resp){return resp.json();})
    .then(function(j){
      if(j.code!==0)throw new Error(j.message||'搜索失败');
      var items=(j.data&&j.data.items)||[];
      var kws=(j.data&&j.data.keywords)||[];
      if(!items.length){r.innerHTML='<div class="search-status">没有找到相关文档</div>';return;}
      var esc=function(s){return String(s==null?'':''+s).replace(/[&<>"']/g,function(c){return {'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c];});};
      // 高亮命中词：转义后按关键字逐段包裹，避免正则元字符与 XSS
      var hi=function(s){var out=esc(s);kws.forEach(function(k){if(!k)return;var kk=esc(k);if(!kk)return;var low=out.toLowerCase(),needle=kk.toLowerCase(),from=0,parts=[],p;
        while((p=low.indexOf(needle,from))>=0){parts.push(out.slice(from,p));parts.push('<mark class="search-hit">'+out.slice(p,p+kk.length)+'</mark>');from=p+kk.length;}
        if(parts.length){parts.push(out.slice(from));out=parts.join('');}});return out;};
      r.innerHTML=items.map(function(it){
        var url=esc(it.url)+(kws.length?'?hl='+encodeURIComponent(kws.join(' ')):'');
        return '<a class="search-item" href="'+url+'"><span class="search-item-title">'+hi(it.title)+'</span>'+(it.heading?'<span class="search-item-heading">'+hi(it.heading)+'</span>':'')+'<span class="search-item-snippet">'+hi(it.content)+'</span></a>';
      }).join('');
    })
    .catch(function(e){if(e.name==='AbortError')return;r.innerHTML='<div class="search-status">搜索失败，请稍后重试</div>';});
}
// 页面加载后：若 URL 带 hl=关键字，定位正文中命中文本并高亮 3s
(function(){
  try{
    var hl=new URLSearchParams(location.search).get('hl');
    if(!hl)return;
    var kws=hl.split(/[\s,，、]+/).filter(Boolean).slice(0,6);
    if(!kws.length)return;
    var root=document.querySelector('.content');if(!root)return;
    var walker=document.createTreeWalker(root,NodeFilter.SHOW_TEXT,null);
    var targets=[];var node;
    while((node=walker.nextNode())){
      var txt=node.nodeValue||'';
      if(!kws.some(function(k){return txt.toLowerCase().indexOf(k.toLowerCase())>=0;}))continue;
      var p=node.parentElement;
      if(p&&p.closest('script,style,.header-anchor'))continue;
      targets.push(node);
    }
    var firstMark=null;
    targets.forEach(function(n){
      var frag=document.createDocumentFragment();var txt=n.nodeValue;var lower=txt.toLowerCase();var i=0,last=0;
      // 逐个关键字找最早命中位置，合并成区间后切段包裹
      var cuts=[];
      kws.forEach(function(k){var p=lower.indexOf(k.toLowerCase());if(p>=0)cuts.push([p,p+k.length]);});
      cuts.sort(function(a,b){return a[0]-b[0];});
      var merged=[];
      cuts.forEach(function(c){if(merged.length&&c[0]<=merged[merged.length-1][1]){merged[merged.length-1][1]=Math.max(merged[merged.length-1][1],c[1]);}else{merged.push([c[0],c[1]]);}});
      merged.forEach(function(c){frag.appendChild(document.createTextNode(txt.slice(last,c[0])));var mk=document.createElement('mark');mk.className='search-flash';mk.textContent=txt.slice(c[0],c[1]);frag.appendChild(mk);if(!firstMark)firstMark=mk;last=c[1];});
      frag.appendChild(document.createTextNode(txt.slice(last)));
      n.parentNode.replaceChild(frag,n);
    });
    if(firstMark){firstMark.scrollIntoView({block:'center',behavior:'smooth'});setTimeout(function(){document.querySelectorAll('.search-flash').forEach(function(m){m.replaceWith(document.createTextNode(m.textContent));});},3000);}
  }catch(e){}
})();
document.addEventListener('keydown',function(e){if(e.key==='Escape'){var o=document.getElementById('searchOverlay');if(o&&!o.hidden)wikiSearchClose();}});
(function(){applyTheme();try{var mq=window.matchMedia('(prefers-color-scheme: dark)');if(mq.addEventListener)mq.addEventListener('change',function(){if(getThemeMode()==='system')applyTheme();});else if(mq.addListener)mq.addListener(function(){if(getThemeMode()==='system')applyTheme();});}catch(e){}})();
document.querySelectorAll('.sidebar a').forEach(function(a){a.addEventListener('click',function(){closeDrawer();document.querySelectorAll('.sidebar a').forEach(function(x){x.classList.remove('active');});a.classList.add('active');});});
// 悬浮目录：点击条目后收起，避免展开态遮挡正文
document.querySelectorAll('.toc-mobile a').forEach(function(a){a.addEventListener('click',function(){var d=a.closest('.toc-mobile');if(d)d.open=false;});});
(function(){var s=document.getElementById('sidebar'),x=0,y=0,tracking=false;s.addEventListener('touchstart',function(e){var t=e.touches[0];if(!t)return;x=t.clientX;y=t.clientY;tracking=true;},{passive:true});s.addEventListener('touchend',function(e){if(!tracking)return;tracking=false;var t=e.changedTouches[0];if(!t)return;var dx=t.clientX-x,dy=t.clientY-y;if(dx<-60&&Math.abs(dx)>Math.abs(dy))closeDrawer();},{passive:true});})();

/* ── 代码高亮 / KaTeX / Mermaid / 代码复制 ── */
(function(){
  // 1) highlight.js：对卡片代码块着色（language-xxx 类名由服务端生成）
  try{if(window.hljs){document.querySelectorAll('.code-block pre code').forEach(function(el){hljs.highlightElement(el);});}}catch(e){}
  // 2) KaTeX 公式：$$...$$ 块级 / $...$ 行内
  try{if(window.renderMathInElement){renderMathInElement(document.body,{
    delimiters:[{left:'$$',right:'$$',display:true},{left:'$',right:'$',display:false}],
    ignoredTags:['script','noscript','style','textarea','pre','code']
  });}}catch(e){}
  // 3) Mermaid：按当前主题初始化并渲染（暗色主题切图配色）
  var mermaidEls=Array.prototype.slice.call(document.querySelectorAll('pre.mermaid'));
  // 首次渲染前保存原始源码：mermaid 会把 <pre> 内容替换成 SVG，主题切换重渲染必须先还原源码
  mermaidEls.forEach(function(el){el.setAttribute('data-mmd-src',el.textContent);});
  function mermaidTheme(){return document.documentElement.classList.contains('dark')?'dark':'default';}
  function renderMermaid(){
    if(!window.mermaid||!mermaidEls.length)return;
    try{
      mermaid.initialize({startOnLoad:false,theme:mermaidTheme(),securityLevel:'strict'});
      mermaidEls.forEach(function(el){
        el.removeAttribute('data-processed');
        el.textContent=el.getAttribute('data-mmd-src')||'';
      });
      mermaid.run({nodes:mermaidEls});
    }catch(e){}
  }
  renderMermaid();
  window.__mwMermaid=renderMermaid;
  // 4) 代码复制：事件委托，命中 .code-copy 复制同卡片 <code> 文本
  var copyTimer=null;
  document.addEventListener('click',function(e){
    var btn=e.target&&e.target.closest?e.target.closest('.code-copy'):null;
    if(!btn)return;
    var block=btn.closest('.code-block');var code=block&&block.querySelector('code');
    var text=code?code.textContent:'';
    function ok(){btn.classList.add('copied');clearTimeout(copyTimer);copyTimer=setTimeout(function(){btn.classList.remove('copied');},1500);}
    if(navigator.clipboard&&navigator.clipboard.writeText){navigator.clipboard.writeText(text).then(ok).catch(function(){legacy();});}else{legacy();}
    function legacy(){var ta=document.createElement('textarea');ta.value=text;ta.style.position='fixed';ta.style.opacity='0';document.body.appendChild(ta);ta.select();try{document.execCommand('copy');ok();}catch(err){}document.body.removeChild(ta);}
  });
})();
// 主题切换后重渲染 mermaid（图配色跟随深/浅）
(function(){var apply=window.applyTheme;window.applyTheme=function(){apply();if(window.__mwMermaid)window.__mwMermaid();};})();
</script>
</body>
</html>
"""

_JINJA = Environment(autoescape=select_autoescape(["html"]))
_TEMPLATE = _JINJA.from_string(PAGE_TEMPLATE)


def _render_page(
    *,
    title: str,
    description: str,
    canonical: str,
    og_title: str,
    faq_json: Optional[str],
    body: str,
    nav_html: str,
    toc_html: str,
    toc_mobile_html: str,
) -> str:
    return _TEMPLATE.render(
        title=title,
        description=description,
        canonical=canonical,
        ogTitle=og_title,
        faqLd=Markup(_faq_json_ld(faq_json)),
        websiteLd=Markup(_WEBSITE_JSON_LD),
        themeScript=Markup(_THEME_SCRIPT),
        themeModeScript=Markup(_THEME_MODE_SCRIPT),
        themeModeKey=THEME_MODE_KEY,
        ogImage=OG_IMAGE,
        body=Markup(body),
        navHtml=Markup(nav_html),
        tocHtml=Markup(toc_html),
        tocMobileHtml=Markup(toc_mobile_html),
    )


# ── 导航树（递归 CTE，过滤整支 deleted_at） ───────────────────────

_NAV_CTE = """
WITH RECURSIVE tree(id, parent_id, node_type, title, slug, sort_order, depth, ord) AS (
    SELECT id, parent_id, node_type, title, slug, sort_order, 0,
           printf('%04d', sort_order)
    FROM kb_nodes
    WHERE parent_id IS NULL AND deleted_at IS NULL
      AND (node_type = 'folder' OR published = 1)
    UNION ALL
    SELECT n.id, n.parent_id, n.node_type, n.title, n.slug, n.sort_order,
           t.depth + 1, t.ord || '/' || printf('%04d', n.sort_order)
    FROM kb_nodes n
    JOIN tree t ON n.parent_id = t.id
    WHERE n.deleted_at IS NULL AND t.depth < :max_depth
      AND (n.node_type = 'folder' OR n.published = 1)
)
SELECT id, parent_id, node_type, title, slug, sort_order, depth, ord
FROM tree ORDER BY ord
"""


async def _nav_rows(db: AsyncSession) -> list[dict]:
    result = await db.execute(text(_NAV_CTE), {"max_depth": MAX_DEPTH})
    return [
        {
            "id": r[0], "parentId": r[1], "nodeType": r[2], "title": r[3],
            "slug": r[4], "sortOrder": r[5], "depth": r[6],
        }
        for r in result
    ]


async def build_nav(db: AsyncSession) -> list[dict]:
    """公开导航树：camelCase 嵌套 JSON，已过滤软删除整支与所有祖先（§5.8）。"""
    rows = await _nav_rows(db)
    by_parent: dict[Optional[int], list[dict]] = {}
    for row in rows:
        node = {
            "id": row["id"],
            "title": row["title"],
            "nodeType": row["nodeType"],
            "url": _wiki_path(row["slug"]) if row["nodeType"] == "doc" else None,
            "children": [],
        }
        by_parent.setdefault(row["parentId"], []).append(node)

    def attach(parent_id: Optional[int]) -> list[dict]:
        children = by_parent.get(parent_id, [])
        for child in children:
            child["children"] = attach(child["id"])
        return children

    return attach(None)


def _nav_html(nodes: list[dict], current_id: Optional[int] = None) -> str:
    parts = ['<ul class="nav-list">']
    for node in nodes:
        title = html.escape(node["title"] or "")
        if node["nodeType"] == "folder":
            parts.append(
                f'<li><details open><summary>{title}</summary>'
                + _nav_html(node["children"], current_id)
                + "</details></li>"
            )
        else:
            active = ' class="active"' if node["id"] == current_id else ""
            url = html.escape(node.get("url") or "#", quote=True)
            parts.append(f'<li><a href="{url}"{active}>{title}</a></li>')
    parts.append("</ul>")
    return "".join(parts)


def _toc_html(toc: list[dict], *, mobile: bool = False) -> str:
    """按标题层级渲染嵌套目录；level 跳跃时按最小层级归一化，保证缩进有意义。"""
    if not toc:
        return ""
    base = min(t["level"] for t in toc)
    nodes: list[dict] = []
    stack: list[dict] = []
    for item in toc:
        level = max(1, min(item["level"] - base + 1, 6))
        node = {
            "level": level,
            "anchor": html.escape(item["anchor"], quote=True),
            "title": html.escape(item["title"]),
            "children": [],
        }
        while stack and stack[-1]["level"] >= level:
            stack.pop()
        if stack:
            stack[-1]["children"].append(node)
        else:
            nodes.append(node)
        stack.append(node)

    def render(items: list[dict]) -> str:
        if not items:
            return ""
        parts = ["<ul>"]
        for n in items:
            parts.append(f'<li><a href="#{n["anchor"]}">{n["title"]}</a>')
            if n["children"]:
                parts.append(render(n["children"]))
            parts.append("</li>")
        parts.append("</ul>")
        return "".join(parts)

    body = render(nodes)
    if mobile:
        return f'<details class="toc-mobile"><summary>本页目录</summary>{body}</details>'
    # PC 目录可折叠：默认展开，点击标题折叠/展开
    return f'<details open><summary>本页目录</summary>{body}</details>'


# ── 页面缓存 ──────────────────────────────────────────────────────


def _cache_get(key: str) -> Optional[str]:
    with _CACHE_LOCK:
        value = PAGE_CACHE.get(key)
        if value is not None:
            PAGE_CACHE.move_to_end(key)
        return value


def _cache_set(key: str, value: str) -> None:
    with _CACHE_LOCK:
        PAGE_CACHE[key] = value
        PAGE_CACHE.move_to_end(key)
        while len(PAGE_CACHE) > CACHE_MAX_ENTRIES:
            PAGE_CACHE.popitem(last=False)


async def _index_version(db: AsyncSession) -> str:
    row = (
        await db.execute(
            text("SELECT value FROM kb_settings WHERE key = 'index_version'")
        )
    ).first()
    return row[0] if row else "0"


# ── 路由 ──────────────────────────────────────────────────────────


@router.get("/sitemap.xml", response_class=Response)
async def wiki_sitemap(db: AsyncSession = Depends(get_db)):
    """sitemap.xml 由后端生成，覆盖全部已发布文档节点（替代 VitePress 构建期产物）。"""
    rows = (
        await db.execute(
            select(KBNode.slug)
            .where(
                KBNode.node_type == "doc",
                KBNode.published == 1,
                KBNode.deleted_at.is_(None),
            )
            .order_by(KBNode.slug)
        )
    ).scalars().all()
    urls = "".join(
        f"<url><loc>{html.escape(_page_url(slug))}</loc></url>" for slug in rows
    )
    xml = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'
        + urls
        + "</urlset>"
    )
    return Response(content=xml, media_type="application/xml")


@router.get("/", response_class=HTMLResponse)
async def wiki_home(request: Request, db: AsyncSession = Depends(get_db)):
    """首页：从导航树渲染目录入口（§5.7）。"""
    nav = await build_nav(db)
    version = await _index_version(db)
    nav_hash = hashlib.md5(
        json.dumps(nav, ensure_ascii=False, sort_keys=True).encode("utf-8")
    ).hexdigest()
    cache_key = f"/|{nav_hash}|{version}"
    cached = _cache_get(cache_key)
    if cached is not None:
        return HTMLResponse(cached)

    nav_html = _nav_html(nav)
    body = (
        "<h1>星穹旅驿 Wiki</h1>"
        "<p>我的世界 1.21 阵营服 / Java 基岩互通服务器文档站：进服指南、"
        "黎明誓约与暮夜同盟阵营玩法、版本支持与服务器规则。</p>"
        + nav_html
    )
    rendered = _render_page(
        title=SITE_TITLE,
        description=SITE_DESCRIPTION,
        canonical=_page_url(""),
        og_title=SITE_NAME,
        faq_json=None,
        body=body,
        nav_html=nav_html,
        toc_html="",
        toc_mobile_html="",
    )
    _cache_set(cache_key, rendered)
    return HTMLResponse(rendered)


@router.get("/assets/{asset_path:path}")
async def wiki_asset(asset_path: str):
    """SSR 前端资源（mermaid / katex / highlight.js），随镜像发布，走 /wiki/assets/。"""
    target = (ASSET_ROOT / asset_path).resolve()
    # 防目录穿越：必须仍在 ASSET_ROOT 内
    if ASSET_ROOT.resolve() not in target.parents or not target.is_file():
        return Response(status_code=404)
    return FileResponse(str(target))


@router.get("/{path:path}", response_class=HTMLResponse)
async def wiki_page(
    path: str, request: Request, db: AsyncSession = Depends(get_db)
):
    """按完整 slug 查已发布文档节点并 SSR；未命中返回后端生成的 404 HTML。"""
    slug = (path or "").strip("/")
    row = (
        await db.execute(
            select(KBNode, KBDocument)
            .join(KBDocument, KBNode.document_id == KBDocument.id)
            .where(
                KBNode.node_type == "doc",
                KBNode.slug == slug,
                KBNode.published == 1,
                KBNode.deleted_at.is_(None),
            )
        )
    ).first()
    if row is None:
        return HTMLResponse(_not_found_html(nav_html=_nav_html(await build_nav(db))), status_code=404)

    node, document = row
    # 祖先整支软删除时，子节点同样不可访问（§7 风险表）
    if await _has_deleted_ancestor(db, node):
        return HTMLResponse(_not_found_html(nav_html=_nav_html(await build_nav(db))), status_code=404)

    version = await _index_version(db)
    content_hash = document.content_hash or hashlib.md5(
        (document.content_md or "").encode("utf-8")
    ).hexdigest()
    # revision 参与缓存 key：改 title/description/faq/slug 等 SEO 字段后立即刷新页面，
    # 但不必 bump index_version（避免无谓触发向量索引重建）。
    cache_key = f"{slug}|{content_hash}|{version}|{node.revision}"
    cached = _cache_get(cache_key)
    if cached is not None:
        return HTMLResponse(cached)

    body_html, toc = _render_markdown(document.content_md or "")
    nav = await build_nav(db)
    rendered = _render_page(
        title=node.title,
        description=_page_description(document.title, node.description or ""),
        canonical=_page_url(slug),
        og_title=_page_og_title(document.title),
        faq_json=node.faq_json,
        body=body_html,
        nav_html=_nav_html(nav, current_id=node.id),
        toc_html=_toc_html(toc),
        toc_mobile_html=_toc_html(toc, mobile=True),
    )
    _cache_set(cache_key, rendered)
    return HTMLResponse(rendered)


async def _has_deleted_ancestor(db: AsyncSession, node: KBNode) -> bool:
    parent_id = node.parent_id
    for _ in range(MAX_DEPTH):
        if parent_id is None:
            return False
        parent = (
            await db.execute(select(KBNode).where(KBNode.id == parent_id))
        ).scalar_one_or_none()
        if parent is None or parent.deleted_at is not None:
            return True
        parent_id = parent.parent_id
    return False


def _not_found_html(*, nav_html: str) -> str:
    return _render_page(
        title=f"页面未找到 | {SITE_NAME}",
        description=SITE_DESCRIPTION,
        canonical=_page_url(""),
        og_title=f"页面未找到 | {SITE_NAME}",
        faq_json=None,
        body="<h1>404 · 页面未找到</h1><p>这个页面不存在或已被移除，请从左侧目录继续浏览。</p>",
        nav_html=nav_html,
        toc_html="",
        toc_mobile_html="",
    )
