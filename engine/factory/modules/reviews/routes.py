from fastapi import Depends, FastAPI

from factory.auth import Owner
from factory.engine import Engine

from . import reviews


def mount(web: FastAPI, engine: Engine, require_owner, session_of) -> None:
    signed_in = Depends(require_owner)
    store = engine.store
    # --- the run review -------------------------------------------------------------------------

    @web.get("/api/reviews")
    async def list_reviews(owner: Owner = signed_in):
        with store.read() as conn:
            return reviews.listing(conn)

    @web.post("/api/reviews")
    async def run_review(owner: Owner = signed_in):
        """Run a review now, whether or not the daily one is on. Refused while another is going."""
        ticket_id = await reviews.run_now(engine, owner.name)
        with store.read() as conn:
            return {"review": reviews.one(conn, ticket_id)}
