"""Quick local probe to verify GEMINI_API_KEY and available models (reads .env)."""

import json
import sys
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app.config import get_settings  # noqa: E402


def main() -> None:
    key = get_settings().gemini_api_key.strip()
    if not key:
        print("GEMINI_API_KEY is empty in .env")
        return

    tests = [
        ("AI Studio /v1beta/models", f"https://generativelanguage.googleapis.com/v1beta/models?key={key}", None),
        (
            "Vertex Express gemini-2.5-flash",
            f"https://aiplatform.googleapis.com/v1/publishers/google/models/gemini-2.5-flash:generateContent?key={key}",
            {"contents": [{"role": "user", "parts": [{"text": "Reply OK"}]}]},
        ),
        (
            "AI Studio gemini-2.5-flash-lite",
            f"https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash-lite:generateContent?key={key}",
            {"contents": [{"role": "user", "parts": [{"text": "Reply OK"}]}]},
        ),
    ]

    for label, url, payload in tests:
        try:
            data = json.dumps(payload).encode() if payload else None
            headers = {"Content-Type": "application/json"} if payload else {}
            req = urllib.request.Request(url, data=data, headers=headers, method="POST" if payload else "GET")
            with urllib.request.urlopen(req, timeout=15) as r:
                body = r.read().decode("utf-8")
                if "models" in label:
                    ms = json.loads(body).get("models", [])
                    flash = [
                        m["name"].replace("models/", "")
                        for m in ms
                        if "flash" in m.get("name", "").lower()
                        and "generateContent" in m.get("supportedGenerationMethods", [])
                    ]
                    print(f"[OK] {label} -> flash models: {flash[:12]}")
                else:
                    print(f"[OK] {label} -> HTTP {r.status}: {body[:200]}")
        except urllib.error.HTTPError as e:
            print(f"[HTTP {e.code}] {label}: {e.read().decode('utf-8')[:240]}")
        except Exception as e:
            print(f"[ERR] {label}: {e}")


if __name__ == "__main__":
    main()
