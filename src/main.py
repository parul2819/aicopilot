"""Application entry point."""

import os

import uvicorn

from src.api.routes import create_app

app = create_app()


def main() -> None:
    """
    Application entry point.

    Input:
        None.

    Output:
        None.

    Purpose:
        Bootstraps and runs the Enterprise AI Delivery Copilot
        application (e.g., starting the FastAPI server via uvicorn).
    """
    host = os.environ.get("API_HOST", "0.0.0.0")
    port = int(os.environ.get("API_PORT", "8000"))
    uvicorn.run(app, host=host, port=port)


if __name__ == "__main__":
    main()
