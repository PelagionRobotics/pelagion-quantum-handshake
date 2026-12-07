"""Small source example for the offline repository discovery guide."""
import os

from fastapi import FastAPI
import httpx

app = FastAPI()


@app.get("/health")
def health():
    return {"status": "ok"}


@app.get("/orders")
async def orders():
    async with httpx.AsyncClient(base_url=os.environ["ORDER_SERVICE_URL"]) as client:
        response = await client.get("/orders")
        response.raise_for_status()
        return response.json()
