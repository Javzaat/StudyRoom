from pathlib import Path
from secrets import token_hex

from app import create_app


ROOT = Path(__file__).resolve().parents[2]

DATABASE = ROOT / "instance" / "performance.db"

assert DATABASE.is_file()

app = create_app({
    "TESTING": False,
    "DATABASE": str(DATABASE),
    "SECRET_KEY": token_hex(32),
    "SESSION_COOKIE_SECURE": False,
})
