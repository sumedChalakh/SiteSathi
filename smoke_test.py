"""End-to-end smoke test against a running local or deployed SiteSaathi URL.

Usage:
    python smoke_test.py https://your-app.onrender.com
"""

import sys

import httpx

FALLBACK_MARKER = "Maaf kijiye, network ya aawaz clear nahi thi"
SMOKE_PROMPT = "Aaj Block A mein slab casting hua, 80 bags cement aur 4 mason the."


def run_smoke_test(
    base_url: str,
    transport: httpx.BaseTransport | None = None,
    timeout: float = 35.0,
) -> bool:
    """Run health, session, real-AI chat extraction, and reports checks."""
    cleaned_url = base_url.rstrip("/")
    client_kwargs: dict = {"base_url": cleaned_url, "timeout": timeout}
    if transport is not None:
        client_kwargs["transport"] = transport

    with httpx.Client(**client_kwargs) as client:
        # 1. GET /health
        health_resp = client.get("/health")
        if health_resp.status_code != 200 or health_resp.json().get("status") != "ok":
            print(f"FAIL: /health returned {health_resp.status_code} {health_resp.text}")
            return False
        print("PASS: GET /health -> ok")

        # 2. POST /api/session
        sess_resp = client.post("/api/session")
        if sess_resp.status_code != 200 or not sess_resp.json().get("session_id"):
            print(f"FAIL: POST /api/session returned {sess_resp.status_code}")
            return False
        session_id = sess_resp.json()["session_id"]
        print(f"PASS: POST /api/session -> {session_id}")

        # 3. POST /api/chat (must prove Gemini extraction worked, not fallback)
        chat_resp = client.post(
            "/api/chat",
            json={
                "session_id": session_id,
                "message": SMOKE_PROMPT,
                "client_turn_id": "smoke-test-turn-1",
            },
        )
        if chat_resp.status_code != 200:
            print(f"FAIL: POST /api/chat returned {chat_resp.status_code} {chat_resp.text}")
            return False

        chat_data = chat_resp.json()
        reply = chat_data.get("reply", "")
        report = chat_data.get("report") or {}
        has_extraction = bool(
            report.get("work_done") or report.get("materials") or report.get("manpower")
        )
        if FALLBACK_MARKER in reply or not has_extraction:
            print(
                "FAIL: POST /api/chat returned fallback or empty extraction "
                f"(state={chat_data.get('state')}, reply={reply!r})"
            )
            return False
        print(f"PASS: POST /api/chat extracted DPR slots (state={chat_data.get('state')})")

        # 4. GET /api/reports
        reports_resp = client.get("/api/reports")
        if reports_resp.status_code != 200 or not isinstance(reports_resp.json(), list):
            print(f"FAIL: GET /api/reports returned {reports_resp.status_code}")
            return False
        print(f"PASS: GET /api/reports -> {len(reports_resp.json())} report(s)")

    return True


def main() -> int:
    if len(sys.argv) != 2 or not sys.argv[1].strip():
        print("Usage: python smoke_test.py BASE_URL")
        return 2

    ok = run_smoke_test(sys.argv[1].strip())
    print("SMOKE TEST PASSED" if ok else "SMOKE TEST FAILED")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
