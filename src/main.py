"""Run a local document chat with python -m src.main."""

import argparse

from . import LLM
from .conversations import HistoryError
from .pipeline import document_id_for_pdf, index_document


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    target = parser.add_mutually_exclusive_group(required=True)
    target.add_argument("--pdf", help="Index a PDF and start a new conversation.")
    target.add_argument("--document", help="Start a chat for a previously indexed document ID.")
    target.add_argument("--resume", help="Resume a conversation by UUID.")
    parser.add_argument("--language", default="English")
    args = parser.parse_args()
    try:
        if args.resume:
            conversation_id = LLM.load_history(args.resume)["conversation_id"]
        else:
            document_id = document_id_for_pdf(args.pdf) if args.pdf else args.document
            if args.pdf:
                index_document(args.pdf)
            conversation_id = LLM.create_conversation(document_id)
        print(f"Conversation ID: {conversation_id}")
        while True:
            query = input("You: ").strip()
            if query.casefold() == "/exit":
                return
            if not query:
                continue
            try:
                response = LLM.chat_turn(query, conversation_id, language=args.language)
            except (LLM.LLMError, HistoryError, ValueError) as exc:
                print(exc)
                continue
            if response["status"] in {"uncited", "invalid_citations"}:
                print(f"Could not verify citation references ({response['status']}).")
                continue
            print(response["answer"])
            for label, source in response["citations"].items():
                print(f"[{label}] {source['source']}, p. {source['page']}")
    except (EOFError, KeyboardInterrupt):
        return
    except (OSError, ValueError, HistoryError) as exc:
        parser.exit(1, f"{exc}\n")


if __name__ == "__main__":
    main()
