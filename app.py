"""Root ASGI entrypoint for Vercel and local execution."""

import sys
import traceback

try:
    from backend.app import app, main
except Exception:
    print("PulseGuard startup error:", file=sys.stderr)
    traceback.print_exc(file=sys.stderr)
    raise

__all__ = ["app", "main"]

if __name__ == "__main__":
    main()
