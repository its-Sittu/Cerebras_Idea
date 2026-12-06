"""Root ASGI entrypoint for Vercel and local execution."""

import json
import sys
import traceback

try:
    from backend.app import app, main
except Exception as startup_exc:
    print("PulseGuard startup error:", file=sys.stderr)
    traceback.print_exc(file=sys.stderr)
    _err_payload = json.dumps({
        "startup_error": type(startup_exc).__name__,
        "detail": str(startup_exc),
        "python": sys.version,
    }).encode("utf-8")

    async def app(scope, receive, send):
        if scope["type"] != "http":
            return
        await send({
            "type": "http.response.start",
            "status": 500,
            "headers": [[b"content-type", b"application/json"]],
        })
        await send({"type": "http.response.body", "body": _err_payload})

    def main() -> None:
        raise startup_exc

__all__ = ["app", "main"]

if __name__ == "__main__":
    main()
