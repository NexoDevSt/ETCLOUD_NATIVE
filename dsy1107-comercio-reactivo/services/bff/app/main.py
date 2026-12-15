import os
import httpx
from fastapi import FastAPI, HTTPException, Request

app = FastAPI(title="BFF - Backend for Frontend")
CRUD_URL = os.getenv("CRUD_SERVICE_URL", "http://ms-crud:8001")


@app.get("/health")
def health():
    return {"status": "ok", "service": "bff"}


@app.post("/api/checkout", status_code=202)
async def checkout(request: Request):
    body = await request.json()
    async with httpx.AsyncClient() as client:
        resp = await client.post(f"{CRUD_URL}/sales", json=body, timeout=10.0)
        if resp.status_code >= 400:
            raise HTTPException(status_code=resp.status_code, detail=resp.text)
        return resp.json()


@app.get("/api/ventas-procesadas")
async def get_processed_sales():
    async with httpx.AsyncClient() as client:
        resp = await client.get(f"{CRUD_URL}/sales/processed", timeout=10.0)
        return resp.json()
