import asyncio
import logging
import os
import signal

from app.flows.collector import run_flow_collector
from app.schema import prepare_database

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")


async def main() -> None:
    prepare_database()
    stop = asyncio.Event()
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        loop.add_signal_handler(sig, stop.set)
    await run_flow_collector(int(os.environ.get("SFLOW_PORT", "6343")), stop)


if __name__ == "__main__":
    asyncio.run(main())
