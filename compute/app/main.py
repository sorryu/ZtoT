from fastapi import FastAPI

app = FastAPI(title="ZtoT compute")


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}
