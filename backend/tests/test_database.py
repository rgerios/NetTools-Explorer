import asyncio

from app.database import MAX_REQUESTS, RequestGate, engine


def test_requests_never_ask_for_more_connections_than_the_pool_has():
    seen = {"now": 0, "most": 0, "done": 0}

    async def app(scope, receive, send):
        seen["now"] += 1
        seen["most"] = max(seen["most"], seen["now"])
        await asyncio.sleep(0.01)
        seen["now"] -= 1
        seen["done"] += 1

    async def go():
        gate = RequestGate(app)
        await asyncio.gather(*(gate({"type": "http", "path": "/api/x"}, None, None) for _ in range(MAX_REQUESTS * 3)))

    asyncio.run(go())
    assert seen["done"] == MAX_REQUESTS * 3 and seen["most"] == MAX_REQUESTS
    assert engine.pool.size() + engine.pool._max_overflow > MAX_REQUESTS
