"""Start the service:  python3 server.py   (PORT env var, default 8000)."""
import os
from pathlib import Path

from alcovia.app import Service, make_server
from alcovia.store import Store

ROOT = Path(__file__).parent

if __name__ == "__main__":
    port = int(os.environ.get("PORT", 8000))
    service = Service(Store(ROOT / "data", ROOT / "actions_log.jsonl"))
    print(f"Alcovia tools listening on http://0.0.0.0:{port}")
    make_server(service, "0.0.0.0", port).serve_forever()
