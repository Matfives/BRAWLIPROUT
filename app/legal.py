"""Textes publics uniquement après validation des mentions propres à l'exploitation."""

import os

from fastapi import APIRouter, HTTPException, Request

from app.analytics import analytics_enabled


def publication():
    if os.getenv("BRAWL_LEGAL_APPROVED") != "1" or analytics_enabled():
        return None
    data = {field: os.getenv("BRAWL_LEGAL_" + field.upper(), "").strip()
            for field in ("host", "transfers", "limits")}
    return data if all(data.values()) else None


def legal_context(request: Request) -> dict:
    return {"legal": publication()}


def legal_router(templates):
    router = APIRouter()

    @router.api_route("/mentions-legales", methods=["GET", "HEAD"])
    @router.api_route("/confidentialite", methods=["GET", "HEAD"])
    def information(request: Request):
        if not publication():
            raise HTTPException(404, headers={"Cache-Control": "no-store"})
        privacy = request.url.path == "/confidentialite"
        return templates.TemplateResponse(
            request=request, name="legal.html", context={"privacy": privacy},
            headers={"Cache-Control": "no-store", "Referrer-Policy": "no-referrer"},
        )

    return router
