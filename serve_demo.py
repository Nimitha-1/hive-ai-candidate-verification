"""One process per private, synthetic-data reviewer demo."""
import os
import secrets
import time
from collections import deque
from pathlib import Path

import uvicorn
from fastapi import Request
from fastapi.responses import JSONResponse


def build():
    key = os.getenv("HIVE_HR_KEY", "").strip()
    if len(key) < 32 or not key.isascii() or not key.isprintable():
        raise SystemExit("Set HIVE_HR_KEY to a fresh random secret of at least 32 ASCII characters.")
    host = os.getenv("HIVE_HOST") or os.getenv("RENDER_EXTERNAL_HOSTNAME") or "localhost"
    if any(c in host for c in "*/: ,"):
        raise SystemExit("Use one hostname without a scheme, wildcard or port.")
    live = os.getenv("HIVE_LIVE", "false").lower() == "true"
    if live and not os.getenv("GROQ_API_KEY", "").strip():
        raise SystemExit("Live demo needs GROQ_API_KEY.")
    data = Path(os.getenv("HIVE_DATA_DIR", "./demo-data")).resolve()
    data.mkdir(parents=True, exist_ok=True)
    os.environ.update(AI_ENABLED=str(live).lower(), LLM_PROVIDER="groq",
                      LANGSMITH_TRACING="false", LANGCHAIN_TRACING_V2="false",
                      DATABASE_URL="sqlite:///" + (data / "records.db").as_posix())
    from app.api.hive import create_room
    app = create_room(key, path=data, live=live, demo_host=host)
    buckets = {"bad": deque(), "chat": deque(), "writes": deque()}

    @app.middleware("http")
    async def limits(request: Request, call_next):
        path = request.url.path
        if path.startswith("/api/"):
            provided = request.headers.get("authorization", "").encode()
            trusted = secrets.compare_digest(provided, ("Bearer "+key).encode())
            name, limit = None, 0
            if path.startswith("/api/hr") and not trusted:
                name, limit = "bad", 20
            elif request.method == "POST":
                name, limit = ("writes", 30) if path.startswith("/api/hr") else ("chat", 40)
            if name:
                q = buckets[name]
                now = time.monotonic()
                while q and q[0] <= now - 60:
                    q.popleft()
                if len(q) >= limit:
                    return JSONResponse({"detail":"Please wait a minute before trying again."},
                                        429, headers={"Retry-After":"60"})
                q.append(now)
            if request.method == "POST":
                size = request.headers.get("content-length", "")
                if not size.isdigit() or len(size)>6 or int(size)>16384:
                    return JSONResponse({"detail":"Request too large or missing length."},413)
        return await call_next(request)
    return app


if __name__ == "__main__":
    uvicorn.run(build(), host=os.getenv("HIVE_BIND","127.0.0.1"),
                port=int(os.getenv("PORT","8012")), access_log=False)
