from fastapi import FastAPI
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from app.engine import analyze
from app.schemas import AnalyzeRequest, AnalyzeResponse


app = FastAPI(title="QueueStorm Investigator")


@app.exception_handler(RequestValidationError)
async def on_validation_error(request, exc):
    return JSONResponse(status_code=400, content={"error": "invalid request body"})


@app.exception_handler(Exception)
async def on_unhandled_error(request, exc):
    return JSONResponse(status_code=500, content={"error": "internal error"})


@app.get("/")
async def root():
    return {"status": "ok"}


@app.get("/health")
async def health():
    return {"status": "ok"}


@app.post("/analyze-ticket", response_model=AnalyzeResponse)
async def analyze_ticket(ticket: AnalyzeRequest):
    if ticket.complaint.strip() == "":
        return JSONResponse(status_code=422, content={"error": "complaint must not be empty"})
    return analyze(ticket)
