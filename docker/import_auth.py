import json
import os
import sys
import tempfile
from pathlib import Path


def main():
    content = sys.stdin.buffer.read(1024 * 1024 + 1)
    if not content or len(content) > 1024 * 1024:
        sys.exit("Invalid Codex authentication file.")
    try:
        value = json.loads(content)
    except (UnicodeError, ValueError):
        sys.exit("Invalid Codex authentication file.")
    if not isinstance(value, dict) or not value:
        sys.exit("Invalid Codex authentication file.")

    home = Path(os.environ["CODEX_HOME"])
    with tempfile.NamedTemporaryFile(dir=home, delete=False) as temporary:
        path = Path(temporary.name)
        try:
            temporary.write(content)
            temporary.flush()
            path.replace(home / "auth.json")
        finally:
            path.unlink(missing_ok=True)
    print("Codex authentication imported.")


if __name__ == "__main__":
    main()
