import asyncio
import sys

if sys.platform.startswith("win"):
    asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())

from config.logging_setup import init_logging

init_logging("webhook")

"""
Webhook-сервер Platega (FastAPI).

Продакшен: python app.py  +  python run_bot.py (отдельный процесс).
Опционально START_BOT_IN_WEBAPP=true — polling в этом же процессе.
"""
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request, HTTPException, Header
from fastapi.responses import JSONResponse
from loguru import logger

from config.settings import settings, warn_unsafe_runtime_config

warn_unsafe_runtime_config()
from db.database import init_db
from db import database as db
from db.connection import close_connection
from db.payment_inbox import persist_event
from services.platega import normalize_platega_status
from services.platega_client import verify_callback_headers
from services.webhook_guard import webhook_rate_limited
from services.fulfillment_queue import (
    drain_fulfillment_queue,
    enqueue_webhook_job,
    start_fulfillment_workers,
    stop_fulfillment_workers,
)
from services.primary_gate import (
    ensure_primary_ready_at_startup,
    primary_unavailable_reason,
    refresh_primary_ready,
)
from bot import start_bot, stop_bot
from bot.shutdown import bind_event_loop, install_uvicorn_shutdown_hook, register_bot_task

install_uvicorn_shutdown_hook()


@asynccontextmanager
async def lifespan(app: FastAPI):
    from services.crypto import validate_encryption_config
    from config.logging_setup import shutdown_session_logging

    db_initialized = False
    workers_started = False
    started_ok = False
    bot_task = None

    try:
        validate_encryption_config()
        bind_event_loop(asyncio.get_running_loop())
        await init_db()
        db_initialized = True
        logger.info("Database ready")
        await ensure_primary_ready_at_startup()
        logger.info("★ Primary ready — webhook server starting")
        await start_fulfillment_workers()
        workers_started = True

        if settings.START_BOT_IN_WEBAPP:
            logger.info("START_BOT_IN_WEBAPP=true — polling в этом процессе")
            bot_task = asyncio.create_task(start_bot(), name="telegram_bot")
            register_bot_task(bot_task)
        else:
            logger.info(
                "Webhook-only mode — polling в отдельном процессе (python run_bot.py)"
            )

        started_ok = True
        yield
    finally:
        logger.info("Shutting down..." if started_ok else "Cleaning up after startup failure...")
        if started_ok and workers_started:
            try:
                await drain_fulfillment_queue()
            except Exception as e:
                logger.warning("Error draining fulfillment queue during shutdown: {}", e)
        if workers_started:
            try:
                await stop_fulfillment_workers()
            except Exception as e:
                logger.warning("Error stopping fulfillment workers during shutdown: {}", e)
        if bot_task is not None:
            try:
                await stop_bot()
            except Exception as e:
                logger.warning("Error stopping bot during shutdown: {}", e)
        if db_initialized:
            try:
                await close_connection()
            except Exception as e:
                logger.warning("Error closing DB connection during shutdown: {}", e)
        logger.info("Shutdown complete")
        shutdown_session_logging(
            reason="webhook_shutdown" if started_ok else "webhook_startup_failed"
        )


app = FastAPI(title="VPN Platega Bot", lifespan=lifespan)


def _health_payload(*, primary_ok: bool) -> dict:
    import os

    from services.fulfillment_queue import fulfillment_queue_status

    payload: dict = {
        "status": "ok" if primary_ok else "unavailable",
        "fulfillment": fulfillment_queue_status(),
        "webhook": {
            "pid": os.getpid(),
            "port": settings.WEBHOOK_PORT,
            "path": settings.WEBHOOK_PATH,
            "start_bot_in_webapp": settings.START_BOT_IN_WEBAPP,
            "rate_limit_per_min": settings.WEBHOOK_RATE_LIMIT_PER_MIN,
        },
    }
    if not primary_ok:
        payload["primary"] = primary_unavailable_reason()
    return payload


@app.get("/health")
async def health():
    primary_ok = await refresh_primary_ready()
    payload = _health_payload(primary_ok=primary_ok)
    if not primary_ok:
        return JSONResponse(status_code=503, content=payload)
    return payload


@app.post(settings.WEBHOOK_PATH)
async def platega_webhook(
    request: Request,
    x_merchant_id: str = Header(None, alias="X-MerchantId"),
    x_secret: str = Header(None, alias="X-Secret"),
):
    """Webhook от Platega — быстрый ответ, тяжёлая работа в очереди."""
    client_ip = request.client.host if request.client else "unknown"
    headers = dict(request.headers)

    if not await verify_callback_headers(headers):
        if webhook_rate_limited(f"unauth:{client_ip}"):
            logger.warning("Unauthorized webhook rate limited from {}", client_ip)
            raise HTTPException(status_code=429, detail="Too many requests")
        logger.warning("Invalid Platega callback headers from {}", client_ip)
        raise HTTPException(status_code=401, detail="Unauthorized")

    if webhook_rate_limited(client_ip):
        logger.warning("Webhook rate limited from {}", client_ip)
        raise HTTPException(status_code=429, detail="Too many requests")

    try:
        body = await request.json()
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid callback JSON") from None
    if not isinstance(body, dict):
        raise HTTPException(status_code=400, detail="Invalid callback body")

    tx_id = body.get("id")
    status = normalize_platega_status(body.get("status") or "")
    payment_method = body.get("paymentMethod")

    if not tx_id or not status:
        return JSONResponse({"ok": True})

    # Проверяем, не относится ли заказ к сайту (source == 'web')
    try:
        payload_val = str(body.get("payload") or "")
        order = await db.get_order_by_platega_tx(tx_id) if tx_id else None
        if not order and payload_val.isdigit():
            order = await db.get_order_by_id(int(payload_val))

        if order and order.get("source") == "web":
            logger.info(
                "Platega webhook tx={} belongs to WEB order #{} -> forwarding to website...",
                tx_id,
                order.get("id"),
            )
            import httpx
            fwd_candidates = []
            cfg_web_url = getattr(settings, "WEBSITE_WEBHOOK_URL", None)
            if cfg_web_url:
                fwd_candidates.append(cfg_web_url)
            for default_fwd in (
                "http://127.0.0.1:8090/api/webhook/platega",
            ):
                if default_fwd not in fwd_candidates:
                    fwd_candidates.append(default_fwd)

            fwd_headers = {"Content-Type": "application/json"}
            if x_merchant_id:
                fwd_headers["X-MerchantId"] = x_merchant_id
            if x_secret:
                fwd_headers["X-Secret"] = x_secret

            async with httpx.AsyncClient(timeout=12.0) as client:
                for candidate_url in fwd_candidates:
                    try:
                        fwd_resp = await client.post(candidate_url, headers=fwd_headers, json=body)
                        if fwd_resp.status_code in (200, 400, 422):
                            return JSONResponse(status_code=fwd_resp.status_code, content=fwd_resp.json())
                    except Exception:
                        continue
            logger.error("Failed to forward webhook to website: all candidates failed")
            return JSONResponse({"ok": False, "error": "Website webhook unavailable"}, status_code=502)
    except Exception as e:
        logger.error("Error inspecting/forwarding order in webhook: {}", e)

    try:
        await persist_event(tx_id, status, body)
    except Exception as error:
        logger.error("Webhook persistence failed: {}", type(error).__name__)
        return JSONResponse({"ok": False, "error": "Webhook storage unavailable"}, status_code=503)
    logger.info(
        "Platega callback: tx={} status={} method={}",
        tx_id,
        status,
        payment_method,
    )

    if not enqueue_webhook_job(tx_id, status, body):
        logger.warning("Webhook wakeup queue saturated; durable event will be polled")

    return JSONResponse({"ok": True})


async def _run_server() -> None:
    import uvicorn

    bind_event_loop(asyncio.get_running_loop())
    config = uvicorn.Config(
        app,
        host=settings.WEBHOOK_HOST,
        port=settings.WEBHOOK_PORT,
        reload=False,
        lifespan="on",
        timeout_graceful_shutdown=8,
    )
    server = uvicorn.Server(config)
    await server.serve()


if __name__ == "__main__":
    asyncio.run(_run_server())
