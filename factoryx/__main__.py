import uvicorn

from .api.app import create_app
from .config import Settings
from .events import setup_logging

if __name__ == "__main__":
    setup_logging()
    s = Settings.from_env()
    # graceful shutdown: uvicorn runs the app lifespan's shutdown (orchestrator.shutdown) on SIGINT/SIGTERM
    uvicorn.run(create_app(s), host=s.host, port=s.port, log_config=None)
