"""python -m src.eval"""

from pathlib import Path

from dotenv import load_dotenv

load_dotenv(Path(__file__).resolve().parents[2] / ".env")

from src.eval.cli import main  # noqa: E402

if __name__ == "__main__":
    raise SystemExit(main())
