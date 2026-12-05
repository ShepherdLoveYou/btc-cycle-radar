"""HTML 页面路由（Jinja2 服务端渲染骨架；数据由前端 JS 拉取）。"""

from __future__ import annotations

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse

from btc_radar import __version__
from btc_radar.domain import registry
from btc_radar.domain.errors import IndicatorNotFound
from btc_radar.i18n import negotiate_lang, translator

router = APIRouter(tags=["pages"])


def resolve_lang(request: Request) -> str:
    """语言优先级：`?lang` → cookie → Accept-Language → 默认。"""
    settings = request.app.state.settings
    query_lang = request.query_params.get("lang")
    if query_lang in {"zh", "en"}:
        return query_lang
    cookie = request.cookies.get("lang")
    if cookie in {"zh", "en"}:
        return cookie
    return negotiate_lang(request.headers.get("accept-language"), settings.default_lang)


def _context(request: Request, lang: str) -> dict[str, object]:
    return {
        "request": request,
        "lang": lang,
        "t": translator(lang),
        "version": __version__,
        "demo_mode": request.app.state.settings.demo_mode,
        "nav": "",
    }


@router.get("/", response_class=HTMLResponse)
async def index(request: Request) -> HTMLResponse:
    lang = resolve_lang(request)
    context = _context(request, lang)
    context["nav"] = "overview"
    return request.app.state.templates.TemplateResponse(request, "index.html", context)


@router.get("/indicator/{indicator_id}", response_class=HTMLResponse)
async def indicator_detail(request: Request, indicator_id: str) -> HTMLResponse:
    lang = resolve_lang(request)
    context = _context(request, lang)
    context["nav"] = "overview"
    try:
        spec = registry.get(indicator_id)
    except IndicatorNotFound:
        context["not_found"] = True
        return request.app.state.templates.TemplateResponse(
            request, "indicator.html", context, status_code=404
        )
    context["spec"] = {
        "id": spec.id,
        "category": spec.category,
        "unit": spec.unit,
        "precision": spec.precision,
        "vote_basis": spec.vote_basis,
        "sub_series": list(spec.sub_series),
        "min_days": spec.min_days,
    }
    context["not_found"] = False
    return request.app.state.templates.TemplateResponse(request, "indicator.html", context)


@router.get("/settings", response_class=HTMLResponse)
async def settings_page(request: Request) -> HTMLResponse:
    lang = resolve_lang(request)
    context = _context(request, lang)
    context["nav"] = "settings"
    return request.app.state.templates.TemplateResponse(request, "settings.html", context)
