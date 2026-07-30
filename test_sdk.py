import asyncio
from polymarket import AsyncPublicClient

async def main():
    async with AsyncPublicClient() as c:
        pages = c.list_markets(closed=False, page_size=2)
        page = await pages.first_page()
        for m in page.items[:2]:
            print("question:", m.question)
            print("condition_id:", m.condition_id)
            print("state:", m.state)
            print("outcomes type:", type(m.outcomes))
            print("outcomes:", m.outcomes)
            print("prices:", m.prices)
            print("---")

asyncio.run(main())
