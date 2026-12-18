import argparse
import os
import secrets
from pathlib import Path

from dotenv import load_dotenv


BASE_DIR = Path(__file__).resolve().parents[2]

load_dotenv(BASE_DIR / ".env")


def main():
    parser = argparse.ArgumentParser()

    parser.add_argument("--live", action="store_true")

    parser.add_argument(
        "--model",
        default=os.getenv("OPENAI_MODEL", "gpt-4.1-mini")
    )

    args = parser.parse_args()

    from app.services.hive_groq import using_groq, groq_model
    if args.live and using_groq():
        if not os.getenv("GROQ_API_KEY", "").strip():
            raise SystemExit("Missing GROQ_API_KEY in .env")
        os.environ["AI_ENABLED"] = "true"
        print("Live provider: Groq | Model:", groq_model())
    elif args.live and os.getenv("LLM_PROVIDER", "openai").strip().lower() != "openai":
        raise SystemExit("Unknown LLM_PROVIDER. Choose groq or openai.")
    elif args.live:
        api_key = os.getenv("OPENAI_API_KEY", "").strip()

        if not api_key:
            raise SystemExit(
                "OPENAI_API_KEY missing. Check your .env file."
            )

        os.environ.update(
            OPENAI_API_KEY=api_key,
            AI_ENABLED="true",
            OPENAI_MODEL=args.model
        )

        print("Live AI mode enabled.")
        print("Model:", args.model)

    else:
        os.environ["AI_ENABLED"] = "false"
        print("Offline mode enabled.")

    os.environ.update(
        LANGSMITH_TRACING="false",
        LANGCHAIN_TRACING_V2="false"
    )

    from app.api.hive import create_room
    import uvicorn

    admin = secrets.token_urlsafe(24)

    app = create_room(admin, live=args.live)

    print("Local HR key (keep private):", admin, flush=True)

    uvicorn.run(
        app,
        host="127.0.0.1",
        port=8012
    )


if __name__ == "__main__":
    main()