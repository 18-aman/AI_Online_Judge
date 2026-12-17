"""Trusted runtime commands and editor templates shared with the web client."""
import json
from pathlib import Path
from typing import Literal

LANGUAGES = json.loads(Path(__file__).with_suffix(".json").read_text(encoding="utf8"))
Language = Literal[*LANGUAGES]
