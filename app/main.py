import asyncio
import logging
import time
from decimal import Decimal
from typing import Optional
from fastapi import FastAPI, HTTPException, Header, Request
from fastapi.responses import ORJSONResponse

from .config import get_config
from .accounts import manager

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
logger = logging.getLogger("mini-api")

app = FastAPI(title="Poly Proxy API", default_response_class=ORJSONResponse)

API_SECRET = None

def dec(v):
    if isinstance(v, Decimal):
        return float(v)
    return v

def market_to_dict(m):
    outcomes = []
    if m.outcomes:
        if m.outcomes.yes:
            outcomes.append({
                "outcome": m.outcomes.yes.label,
                "token_id": str(m.outcomes.yes.token_id) if m.outcomes.yes.token_id else None,
                "price": dec(m.outcomes.yes.price) if m.outcomes.yes.price else None,
            })
        if m.outcomes.no:
            outcomes.append({
                "outcome": m.outcomes.no.label,
                "token_id": str(m.outcomes.no.token_id) if m.outcomes.no.token_id else None,
                "price": dec(m.outcomes.no.price) if m.outcomes.no.price else None,
            })
    prices = {}
    if m.prices:
        prices = {
            "best_bid": dec(m.prices.best_bid),
            "best_ask": dec(m.prices.best_ask),
            "last_trade_price": dec(m.prices.last_trade_price),
            "spread": dec(m.prices.spread),
        }
    event_ids = []
    if m.events:
        for ev in m.events:
            event_ids.append(str(ev.id) if ev.id else None)
    return {
        "condition_id": str(m.condition_id) if m.condition_id else None,
        "question": m.question,
        "slug": m.slug,
        "category": str(m.category) if m.category else None,
        "closed": m.state.closed if m.state else False,
        "accepting_orders": m.state.accepting_orders if m.state else True,
        "neg_risk": m.state.neg_risk if m.state else False,
        "end_date": str(m.state.end_date) if m.state and m.state.end_date else None,
        "event_ids": event_ids,
        "outcomes": outcomes,
        "prices": prices,
    }

@app.on_event("startup")
async def startup():
    global API_SECRET
    cfg = get_config()
    API_SECRET = cfg["server"]["api_secret"]
    await manager.init(cfg)
    logger.info("mini-api started")

@app.on_event("shutdown")
async def shutdown():
    await manager.close()

def verify(x_api_secret: str):
    if x_api_secret != API_SECRET:
        raise HTTPException(status_code=401, detail="Invalid API secret")

@app.get("/health")
async def health():
    return {"status": "ok", "ts": time.time()}

@app.get("/accounts")
async def list_accounts(x_api_secret: str = Header(...)):
    verify(x_api_secret)
    return {
        aid: {"name": a.name, "wallet": a.wallet, "enabled": a.enabled, "connected": a.client is not None}
        for aid, a in manager.accounts.items()
    }

@app.get("/markets")
async def list_markets(
    x_api_secret: str = Header(...),
    closed: bool = False,
    limit: int = 200,
    next_cursor: Optional[str] = None,
):
    verify(x_api_secret)
    pc = manager.public_client
    pages = pc.list_markets(closed=closed, page_size=limit)
    if next_cursor:
        page = await pages.from_cursor(next_cursor).first_page()
    else:
        page = await pages.first_page()
    items = [market_to_dict(m) for m in page.items]
    return {"items": items, "next_cursor": page.next_cursor}

@app.get("/market/{condition_id}")
async def get_market(condition_id: str, x_api_secret: str = Header(...)):
    verify(x_api_secret)
    pc = manager.public_client
    m = await pc.get_market(condition_id=condition_id)
    return market_to_dict(m)

@app.get("/orderbook/{token_id}")
async def get_orderbook(token_id: str, x_api_secret: str = Header(...)):
    verify(x_api_secret)
    pc = manager.public_client
    book = await pc.get_order_book(token_id=token_id)
    return {
        "token_id": str(book.token_id) if book.token_id else token_id,
        "bids": [{"price": dec(b.price), "size": dec(b.size)} for b in book.bids] if book.bids else [],
        "asks": [{"price": dec(a.price), "size": dec(a.size)} for a in book.asks] if book.asks else [],
        "last_trade_price": dec(book.last_trade_price) if book.last_trade_price else None,
    }

@app.get("/midpoint/{token_id}")
async def get_midpoint(token_id: str, x_api_secret: str = Header(...)):
    verify(x_api_secret)
    pc = manager.public_client
    mid = await pc.get_midpoint(token_id=token_id)
    return {"token_id": token_id, "midpoint": dec(mid)}

@app.get("/price/{token_id}")
async def get_price(token_id: str, side: str = "BUY", x_api_secret: str = Header(...)):
    verify(x_api_secret)
    pc = manager.public_client
    price = await pc.get_price(token_id=token_id, side=side)
    return {"token_id": token_id, "side": side, "price": dec(price)}

@app.get("/prices")
async def get_prices(x_api_secret: str = Header(...), token_ids: str = ""):
    verify(x_api_secret)
    pc = manager.public_client
    ids = [t.strip() for t in token_ids.split(",") if t.strip()]
    results = {}
    for tid in ids:
        try:
            p = await pc.get_midpoint(token_id=tid)
            results[tid] = dec(p)
        except Exception:
            results[tid] = None
    return results

@app.get("/portfolio/{account_id}")
async def get_portfolio(account_id: str, x_api_secret: str = Header(...)):
    verify(x_api_secret)
    acc = manager.get(account_id)
    vals = await acc.client.get_portfolio_values()
    return str(vals)

@app.get("/positions/{account_id}")
async def get_positions(
    account_id: str,
    x_api_secret: str = Header(...),
    market: Optional[str] = None,
):
    verify(x_api_secret)
    acc = manager.get(account_id)
    kwargs = {}
    if market:
        kwargs["market"] = [market]
    pages = acc.client.list_positions(**kwargs)
    page = await pages.first_page()
    return {"items": [str(p) for p in page.items]}

@app.post("/order/{account_id}")
async def place_order(account_id: str, request: Request, x_api_secret: str = Header(...)):
    verify(x_api_secret)
    acc = manager.get(account_id)
    body = await request.json()
    order_type = body.get("type", "MARKET")
    try:
        if order_type == "MARKET":
            resp = await acc.client.place_market_order(
                token_id=body["token_id"],
                side=body["side"],
                amount=str(body["amount"]),
            )
        elif order_type == "LIMIT":
            resp = await acc.client.place_limit_order(
                token_id=body["token_id"],
                side=body["side"],
                price=str(body["price"]),
                size=str(body["size"]),
            )
        else:
            raise HTTPException(400, f"Unknown order type: {order_type}")
        return {
            "ok": resp.ok if hasattr(resp, 'ok') else True,
            "order_id": resp.order_id if hasattr(resp, 'order_id') else None,
            "message": getattr(resp, 'message', None),
        }
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Order error: {e}")
        return {"ok": False, "error": str(e)}

@app.post("/cancel/{account_id}")
async def cancel_order(account_id: str, request: Request, x_api_secret: str = Header(...)):
    verify(x_api_secret)
    acc = manager.get(account_id)
    body = await request.json()
    resp = await acc.client.cancel_order(order_id=body["order_id"])
    return {"ok": True, "result": str(resp)}

@app.post("/cancel_all/{account_id}")
async def cancel_all(account_id: str, x_api_secret: str = Header(...)):
    verify(x_api_secret)
    acc = manager.get(account_id)
    resp = await acc.client.cancel_all()
    return {"ok": True, "result": str(resp)}

@app.get("/open_orders/{account_id}")
async def get_open_orders(account_id: str, x_api_secret: str = Header(...)):
    verify(x_api_secret)
    acc = manager.get(account_id)
    pages = acc.client.list_open_orders()
    page = await pages.first_page()
    return {"items": [str(o) for o in page.items]}

@app.get("/trades/{account_id}")
async def get_trades(account_id: str, x_api_secret: str = Header(...)):
    verify(x_api_secret)
    acc = manager.get(account_id)
    pages = acc.client.list_account_trades()
    page = await pages.first_page()
    return {"items": [str(t) for t in page.items]}

@app.get("/events")
async def list_events(
    x_api_secret: str = Header(...),
    closed: bool = False,
    limit: int = 50,
):
    verify(x_api_secret)
    pc = manager.public_client
    pages = pc.list_events(closed=closed, page_size=limit)
    page = await pages.first_page()
    items = []
    for e in page.items:
        items.append({
            "id": str(e.id) if e.id else None,
            "title": e.title,
            "slug": e.slug,
            "markets_count": len(e.markets) if e.markets else 0,
        })
    return {"items": items, "next_cursor": page.next_cursor}

@app.get("/event/{event_id}")
async def get_event(event_id: str, x_api_secret: str = Header(...)):
    verify(x_api_secret)
    pc = manager.public_client
    e = await pc.get_event(id=event_id)
    markets = []
    for m in (e.markets or []):
        outcomes = []
        if m.outcomes:
            if m.outcomes.yes:
                outcomes.append({"outcome": m.outcomes.yes.label, "token_id": str(m.outcomes.yes.token_id) if m.outcomes.yes.token_id else None, "price": dec(m.outcomes.yes.price) if m.outcomes.yes.price else None})
            if m.outcomes.no:
                outcomes.append({"outcome": m.outcomes.no.label, "token_id": str(m.outcomes.no.token_id) if m.outcomes.no.token_id else None, "price": dec(m.outcomes.no.price) if m.outcomes.no.price else None})
        markets.append({
            "condition_id": str(m.condition_id) if m.condition_id else None,
            "question": m.question,
            "slug": m.slug,
            "outcomes": outcomes,
            "prices": {"best_bid": dec(m.prices.best_bid) if m.prices and m.prices.best_bid else None, "best_ask": dec(m.prices.best_ask) if m.prices and m.prices.best_ask else None},
            "closed": m.state.closed if m.state else False,
        })
    return {"id": str(e.id) if e.id else None, "title": e.title, "slug": e.slug, "markets": markets}

@app.get("/event_arb/{event_id}")
async def check_event_arb(event_id: str, x_api_secret: str = Header(...)):
    verify(x_api_secret)
    pc = manager.public_client
    e = await pc.get_event(id=event_id)
    yes_prices = []
    for m in (e.markets or []):
        if m.state and m.state.closed:
            continue
        if m.outcomes and m.outcomes.yes and m.outcomes.yes.price:
            yes_prices.append({"question": m.question[:50], "yes_price": float(m.outcomes.yes.price), "token_id": str(m.outcomes.yes.token_id) if m.outcomes.yes.token_id else None})
    total_yes = sum(p["yes_price"] for p in yes_prices)
    return {"event": e.title, "num_markets": len(yes_prices), "sum_yes_prices": total_yes, "arb_gap": 1.0 - total_yes, "markets": yes_prices}

@app.get("/search")
async def search(q: str, x_api_secret: str = Header(...), limit: int = 20):
    verify(x_api_secret)
    pc = manager.public_client
    result = await pc.search(query=q, page_size=limit)
    return {"result": str(result)}
