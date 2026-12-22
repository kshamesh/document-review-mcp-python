"""Start a single authenticated, stateless HTTP worker."""

import logging

import uvicorn
from pydantic import ValidationError

from .config import Settings
from .server import create_app


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s %(message)s")
    # HTTP debug logging can include request URLs. Keep third-party clients quiet.
    for name in ("httpx", "httpx2", "azure", "msal"):
        logging.getLogger(name).setLevel(logging.WARNING)
    try:
        settings = Settings()
    except ValidationError as error:
        # Exclude inputs and exception contexts, both of which may contain credentials.
        fields = ", ".join(".".join(map(str, item["loc"])) for item in error.errors())
        raise SystemExit(f"Invalid configuration fields: {fields}") from None
    uvicorn.run(
        create_app(settings),
        host="0.0.0.0",
        port=settings.port,
        proxy_headers=False,
        access_log=False,
    )


if __name__ == "__main__":
    main()
