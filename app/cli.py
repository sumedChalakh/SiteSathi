"""Terminal chat loop for manual testing of Stage 1 text-only agent."""

import json

from app.agent import agent_turn
from app.config import get_settings, has_gemini_api_key
from app.schemas import Session
from app.state import ConfirmConflictError, confirm_session


def main() -> None:
    """Run an interactive terminal DPR session."""
    if not has_gemini_api_key():
        print("Warning: GEMINI_API_KEY is not configured. Fallback responses will be used.")

    settings = get_settings()
    print(f"SiteSaathi CLI (model: {settings.gemini_model})")
    print("Commands: /state (inspect report), /confirm (backend save check), /quit (exit)\n")

    session = Session()
    print("SiteSaathi [gathering]: Namaste! Aaj site par kya kaam hua?")

    while True:
        try:
            user_text = input("\nYou: ").strip()
        except (EOFError, KeyboardInterrupt):
            print("\nExiting SiteSaathi CLI.")
            break

        if not user_text:
            continue
        if user_text.lower() in ("/quit", "quit", "exit"):
            print("Exiting SiteSaathi CLI.")
            break
        if user_text.lower() == "/state":
            print(f"State: {session.state}")
            print(json.dumps(session.report.model_dump(mode="json"), indent=2))
            continue
        if user_text.lower() == "/confirm":
            try:
                _, already_saved = confirm_session(session)
                if already_saved:
                    print("Backend: Report already confirmed and saved (idempotent).")
                else:
                    print("Backend: Report confirmed and marked saved (supervisor-reported, not verified).")
            except ConfirmConflictError as exc:
                print(f"Backend rejected confirm (409 conflict): {exc}")
            continue

        session, response = agent_turn(session, user_text)
        print(f"SiteSaathi [{session.state}]: {response.reply}")
        if response.missing:
            print(f"  Missing: {', '.join(response.missing)}")


if __name__ == "__main__":
    main()
