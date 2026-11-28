import logging

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.api import admin, chat, customer, images
from app.config import get_settings
from app.services.common import ServiceError

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
settings = get_settings()

app = FastAPI(title="NovaShip API", version="1.0.0",
              description="E-commerce and shipment platform with an LLM shopping & logistics agent. Payments and carrier events are simulated.")
app.add_middleware(CORSMiddleware, allow_origins=[o.strip() for o in settings.cors_origins.split(",")], allow_credentials=True,
                   allow_methods=["*"], allow_headers=["*"])


@app.exception_handler(ServiceError)
async def service_error_handler(request: Request, exc: ServiceError):
    return JSONResponse(status_code=exc.status, content={"error": exc.to_dict()})


@app.exception_handler(RequestValidationError)
async def validation_handler(request: Request, exc: RequestValidationError):
    return JSONResponse(status_code=422, content={"error": {"code": "invalid_request", "message": "Invalid request.",
                                                            "details": [{"field": ".".join(map(str, e["loc"])), "msg": e["msg"]} for e in exc.errors()[:8]]}})


@app.middleware("http")
async def security_headers(request: Request, call_next):
    resp = await call_next(request)
    resp.headers["X-Content-Type-Options"] = "nosniff"
    resp.headers["X-Frame-Options"] = "DENY"
    resp.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    return resp


app.include_router(customer.router, prefix="/api", tags=["customer"])
app.include_router(chat.router, prefix="/api", tags=["assistant"])
app.include_router(admin.router, prefix="/api", tags=["admin"])
app.include_router(images.router, prefix="/api", tags=["images"])


@app.get("/api/health")
def health():
    return {"status": "ok"}
