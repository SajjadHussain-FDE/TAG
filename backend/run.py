"""Start the API:  python run.py   (run from the backend/ folder)."""
import uvicorn

from app.config import settings

if __name__ == "__main__":
    dev = settings.environment == "development"
    uvicorn.run(
        "app.main:app",
        host="127.0.0.1" if dev else "0.0.0.0",
        port=settings.port,
        reload=dev,
    )
