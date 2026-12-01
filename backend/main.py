"""BEA Digital Identity & Biometric Mobile Banking FastAPI Application."""
from contextlib import asynccontextmanager
from pathlib import Path
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from backend.database import init_db, seed_demo_accounts
from backend.routers import admin, auth, biometric, mobile_demo, onboarding, payments, wallet
from pipeline.config_loader import init_env

FRONTEND_DIST = Path(__file__).resolve().parents[1] / "frontend" / "dist"


@asynccontextmanager
async def lifespan(_app: FastAPI):
    init_env()
    init_db()
    seed_demo_accounts()
    yield


app = FastAPI(
    title="BEA Algérie — AI-Powered Biometric Banking & Digital Identity API",
    version="1.0.0",
    description="TECHNOCRAFT ENSIA x BEA: ID Front/Back Deep OCR, Age-Adaptive Face Biometrics, KYC Truth Verification, and Zero-Trust Payment Auth.",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/api/v1/health")
def health_check():
    return {"status": "ok", "service": "bea-biometric-banking"}


app.include_router(auth.router)
app.include_router(onboarding.router)
app.include_router(biometric.router)
app.include_router(wallet.router)
app.include_router(payments.router)
app.include_router(admin.router)
app.include_router(mobile_demo.router)

if FRONTEND_DIST.exists():
    assets_dir = FRONTEND_DIST / "assets"
    if assets_dir.exists():
        app.mount("/assets", StaticFiles(directory=str(assets_dir)), name="frontend_assets")

    @app.get("/bea-logo.png")
    def serve_bea_logo():
        return FileResponse(str(FRONTEND_DIST / "bea-logo.png"))

    @app.get("/bea-logo-light.png")
    def serve_bea_logo_light():
        return FileResponse(str(FRONTEND_DIST / "bea-logo-light.png"))

    @app.get("/")
    def serve_bea_spa_root():
        return FileResponse(str(FRONTEND_DIST / "index.html"))


@app.get("/admin")
@app.get("/admin/{subpath:path}")
def serve_admin_spa(subpath: str = ""):
    from fastapi import HTTPException as _SpaHTTPException
    from fastapi.responses import FileResponse as _SpaFileResponse

    index_html = FRONTEND_DIST / "index.html"
    if not index_html.exists():
        raise _SpaHTTPException(status_code=404, detail="Frontend bundle not built")
    return _SpaFileResponse(str(index_html))
