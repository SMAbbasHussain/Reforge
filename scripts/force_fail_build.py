import asyncio

from sqlalchemy import text

from reforge_api.db import engine


async def main() -> None:
    bid = "bld_fd2d06d7113848c084b8c9dc8d1691de"
    async with engine.begin() as conn:
        row = (
            await conn.execute(
                text("SELECT status, current_stage, cancel_requested, pause_requested FROM builds WHERE id = :i"),
                {"i": bid},
            )
        ).first()
        print("before:", row)
        await conn.execute(
            text("UPDATE builds SET status = 'failed', failure_summary = 'cancelled by operator' WHERE id = :i"),
            {"i": bid},
        )
    await engine.dispose()
    print("forced failed")


asyncio.run(main())
