import os
import yaml
from pathlib import Path
from dotenv import load_dotenv

load_dotenv(Path(__file__).parent.parent / ".env")

_cfg = None

def load_config():
    global _cfg
    path = Path(__file__).parent.parent / "config.yaml"
    raw = path.read_text()
    for k, v in os.environ.items():
        raw = raw.replace(f"${{{k}}}", v)
    _cfg = yaml.safe_load(raw)
    return _cfg

def get_config():
    if _cfg is None:
        load_config()
    return _cfg
