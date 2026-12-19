"""Request handling (transport-independent) and the HTTP server."""
import json
import re
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from .access import ROLES, resolve_caller
from .errors import ToolError
from .registry import BY_NAME, describe
from .tools import Ctx, missing_student_id

TYPES = {"string": str, "object": dict}


def _validate(args, schema):
    """Minimal JSON-schema check: required, additionalProperties, type, enum, pattern."""
    for name in schema["required"]:
        if name not in args or args[name] is None:
            raise ToolError("invalid_request", f"Missing required argument '{name}'.")
    for name, value in args.items():
        spec = schema["properties"].get(name)
        if spec is None:
            raise ToolError("invalid_request", f"Unknown argument '{name}'.")
        if value is None:
            continue  # optional argument sent as null == omitted
        if not isinstance(value, TYPES[spec["type"]]):
            raise ToolError("invalid_request", f"Argument '{name}' must be a {spec['type']}.")
        if "enum" in spec and value not in spec["enum"]:
            raise ToolError("invalid_request", f"Argument '{name}' must be one of {spec['enum']}.")
        if "pattern" in spec and not re.match(spec["pattern"], value.strip()):
            raise ToolError("invalid_request", f"Argument '{name}' has the wrong format.")


class Service:
    def __init__(self, store):
        self.store = store
        self.lock = threading.Lock()

    def call(self, tool_name, body):
        tool = BY_NAME.get(tool_name)
        if tool is None:
            return {"ok": False, "error": {"code": "not_found", "message": f"Unknown tool '{tool_name}'."}}
        try:
            if not isinstance(body, dict):
                raise ToolError("invalid_request", "Body must be a JSON object.")
            caller_id, role, args = body.get("caller_id"), body.get("role"), body.get("args", {})
            if not isinstance(caller_id, str) or role not in ROLES or not isinstance(args, dict):
                raise ToolError("invalid_request", "Need caller_id (string), role (teen|parent|coach), args (object).")
            with self.lock:
                caller = resolve_caller(self.store, caller_id, role)
                ctx = Ctx(self.store, caller)
                if "student_id" in tool["schema"]["properties"] and args.get("student_id") is None:
                    raise missing_student_id(ctx)
                _validate(args, tool["schema"])
                data = tool["handler"](ctx, args)
            return {"ok": True, "data": data}
        except ToolError as e:
            return {"ok": False, "error": {"code": e.code, "message": e.message}}

    def reset(self):
        with self.lock:
            self.store.reset()
        return {"ok": True, "data": {"reset": True}}


def make_server(service, host="127.0.0.1", port=8000):
    class Handler(BaseHTTPRequestHandler):
        def _send(self, status, payload):
            raw = json.dumps(payload).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

        def do_GET(self):
            if self.path.rstrip("/") == "/tools":
                self._send(200, describe())
            else:
                self._send(404, {"ok": False, "error": {"code": "not_found", "message": "Unknown path."}})

        def do_POST(self):
            path = self.path.split("?")[0].rstrip("/")
            raw = self.rfile.read(int(self.headers.get("Content-Length") or 0))
            if path == "/reset":
                return self._send(200, service.reset())
            if path.startswith("/tools/"):
                try:
                    body = json.loads(raw or b"{}")
                except ValueError:
                    return self._send(200, {"ok": False, "error": {"code": "invalid_request",
                                                                   "message": "Body is not valid JSON."}})
                return self._send(200, service.call(path[len("/tools/"):], body))
            self._send(404, {"ok": False, "error": {"code": "not_found", "message": "Unknown path."}})

        def log_message(self, *args):
            pass

    return ThreadingHTTPServer((host, port), Handler)
