"""Keep installed program files separate from the current user's state."""
import os
import sys
from pathlib import Path

VERSION = "0.8.1"
FROZEN = bool(getattr(sys, "frozen", False))
ROOT = Path(__file__).resolve().parent
STATE = (Path(os.environ.get("LOCALAPPDATA", Path.home())) / "RadDadClipBot") if FROZEN else ROOT
DATA = STATE / "data"
MODEL = STATE / "models" / "vosk-model-small-en-us-0.15"
UPDATE_CACHE = STATE / "updates"
APP_MUTEX = "Local\\RadDadClipBotDesktop"
