from __future__ import annotations

import asyncio

from app.core.config import get_settings
from app.db.session import get_sessionmaker
from app.services.aws_clients import Boto3S3StorageClient
from app.services.style_service import StyleService


async def _run() -> int:
    settings = get_settings()
    sessionmaker = get_sessionmaker()
    async with sessionmaker() as session:
        summary = await StyleService(
            session,
            settings,
            Boto3S3StorageClient(settings),
        ).drain_artifact_cleanup_outbox()
    print(
        "artifact cleanup:"
        f" attempted={summary.attempted}"
        f" succeeded={summary.succeeded}"
        f" failed={summary.failed}"
    )
    return 1 if summary.failed else 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(_run()))
