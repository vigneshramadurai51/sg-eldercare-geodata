"""Settings read from environment variables."""

import os

# Matches docker-compose.yml, so local development needs no setup.
DEFAULT_DATABASE_URL = "postgresql://eldercare:eldercare_dev@localhost:5432/eldercare"


def database_url() -> str:
    return os.environ.get("DATABASE_URL", DEFAULT_DATABASE_URL)
