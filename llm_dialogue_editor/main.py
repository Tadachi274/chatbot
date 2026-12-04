from pathlib import Path
import sys


if __package__ in (None, "", "llm_dialogue_editor"):
    chatbot_dir = Path(__file__).resolve().parents[1]
    parent_dir = chatbot_dir.parent
    if str(parent_dir) not in sys.path:
        sys.path.insert(0, str(parent_dir))
    __package__ = "chatbot.llm_dialogue_editor"

from .app import main


if __name__ == "__main__":
    main()
