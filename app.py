"""Root ASGI entrypoint for Vercel and local execution."""

from backend.app import app, main

__all__ = ["app", "main"]

if __name__ == "__main__":
    main()
