"""Groq transport for HiVe structured extraction and address checks."""
import os
from types import SimpleNamespace

from openai import OpenAI, OpenAIError
from pydantic import ValidationError


def using_groq():
    return os.getenv("LLM_PROVIDER", "").strip().lower() == "groq"


def groq_model():
    return os.getenv("GROQ_MODEL", "").strip() or "openai/gpt-oss-20b"


class GroqAdapter:
    """Expose the responses.parse subset expected by the existing services."""
    def __init__(self):
        key = os.getenv("GROQ_API_KEY", "").strip()
        if not key:
            raise SystemExit("Set GROQ_API_KEY in the project .env file.")
        self.model = groq_model()
        self.sdk = OpenAI(api_key=key, base_url="https://api.groq.com/openai/v1",
                          timeout=25, max_retries=0)
        self.responses = self
        self.parsed_count = 0

    def parse(self, *, input, text_format, model=None, store=False,
              instructions=None, **kwargs):
        # Use the Groq model even if older code supplies an OpenAI model name.
        messages = [{"role":"user", "content":input}] if isinstance(input, str) else list(input)
        if instructions:
            messages.insert(0, {"role":"system", "content":instructions})
        messages = [dict(m, role="system") if m.get("role")=="developer" else m
                    for m in messages]
        try:
            completion = self.sdk.chat.completions.parse(
                model=self.model, messages=messages, response_format=text_format)
            if not completion.choices:
                raise ValueError("Empty Groq response")
            choice = completion.choices[0]
            if choice.finish_reason != "stop" or choice.message.parsed is None:
                raise ValueError("No usable structured result")
            result = text_format.model_validate(choice.message.parsed)
        except (OpenAIError, ValidationError, ValueError, TimeoutError) as exc:
            print("Groq error", text_format.__name__, type(exc).__name__,
                  "HTTP", getattr(exc, "status_code", None),
                  "code", getattr(exc, "code", None), flush=True)
            raise
        self.parsed_count += 1
        print("Groq parsed", text_format.__name__, flush=True)
        return SimpleNamespace(output_parsed=result, output_text=result.model_dump_json())


def check():
    from pathlib import Path
    from dotenv import load_dotenv
    from app.services.hive_extract import extract
    load_dotenv(Path(__file__).resolve().parents[2] / ".env")
    if not using_groq():
        raise SystemExit("Set LLM_PROVIDER=groq in .env and check terminal overrides.")
    client = GroqAdapter()
    try:
        _, fields, route = extract("My email is demo@example.com", "email",
                                   {"email"}, client, client.model)
        print("Extraction route:", route)
        if route != "model" or fields != {"email":"demo@example.com"}:
            raise SystemExit("Groq extraction check failed.")
        print("PASS - Groq extracted the fictional email.")
        import sys
        if "--address" in sys.argv:
            os.environ["AI_ENABLED"] = "true"
            from app.services.llm_service import LLMService
            service = LLMService()
            service.client = client
            before = client.parsed_count
            address = service.assess_address("Kakkanad, Kochi, India")
            if client.parsed_count <= before or address is None:
                raise SystemExit("Address check failed. Check the address service and its schema.")
            print("PASS - Groq returned a structured address assessment.")
    finally:
        client.sdk.close()


if __name__ == "__main__":
    check()
