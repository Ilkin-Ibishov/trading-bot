import logging
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from backend.core.config import settings
from backend.modules.strategy_state.ssm import StrategyStateModule
from backend.modules.market_data.mdm import MarketDataModule
from backend.modules.ground_truth.gte import gte
from backend.api.routes import execution, dashboard
from backend.db.session import init_db # Keep this for now, as the snippet was incomplete regarding its removal

logger = logging.getLogger(__name__)

app = FastAPI(title="AI Trading Validation Engine")

mdm = MarketDataModule()

@app.on_event("startup")
async def startup_event():
    logger.info("Starting up Trading Laboratory...")
    StrategyStateModule.init_system_locks()
    mdm.initialize_market_state() # Phase 15 Pre-Warm
    gte.start_background_thread()
    logger.info("System Initialized.")
    # Initialize Sync Database MVP - Re-adding init_db here based on original context,
    # as the provided snippet was incomplete about its final placement/removal.
    init_db()


# CORS for Next.js frontend
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:3000"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(execution.router, prefix="/api/v1/execution", tags=["Execution Pipeline"])
app.include_router(dashboard.router, prefix="/api/v1/dashboard", tags=["Operator Dashboard"])

@app.get("/health")
def health_check():
    return {"status": "ok", "message": "MVP AI Evaluation Laboratory API is running"}
