import os
import shutil
import uuid
from fastapi import FastAPI, UploadFile, File, Depends, HTTPException
from fastapi.responses import JSONResponse
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy.orm import Session
from celery import Celery

from .database import get_db, Transaction, engine, Base, wait_for_database

# Wait for Postgres to be ready before creating tables.
wait_for_database()
Base.metadata.create_all(bind=engine)

app = FastAPI(title="Ingestion & API Gateway")

# Enable CORS for frontend
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Celery Setup for enqueuing tasks
broker_url = os.getenv("REDIS_URL", "redis://localhost:6379/0")
celery_client = Celery("ocr_tasks", broker=broker_url)

UPLOAD_DIR = "/app/uploads"
os.makedirs(UPLOAD_DIR, exist_ok=True)

@app.post("/scan")
async def scan_invoice(file: UploadFile = File(...), db: Session = Depends(get_db)):
    if not file.filename.endswith((".pdf", ".png", ".jpg", ".jpeg")):
        raise HTTPException(status_code=400, detail="Unsupported file format")

    # Generate unique ID and save file
    file_id = str(uuid.uuid4())
    ext = os.path.splitext(file.filename)[1]
    safe_filename = f"{file_id}{ext}"
    file_path = os.path.join(UPLOAD_DIR, safe_filename)

    with open(file_path, "wb") as buffer:
        shutil.copyfileobj(file.file, buffer)

    # Create DB transaction
    txn = Transaction(
        file_name=file.filename,
        file_path=file_path,
        status="PENDING"
    )
    db.add(txn)
    db.commit()
    db.refresh(txn)

    # Push to message broker
    celery_client.send_task(
        "process_invoice_task",
        args=[txn.id, file_path]
    )

    return JSONResponse({
        "transaction_id": txn.id,
        "file_id": file_id,
        "status": "PENDING",
        "message": "File uploaded and queued for processing"
    })

@app.get("/status/{transaction_id}")
def get_status(transaction_id: int, db: Session = Depends(get_db)):
    txn = db.query(Transaction).filter(Transaction.id == transaction_id).first()
    if not txn:
        raise HTTPException(status_code=404, detail="Transaction not found")
        
    return {
        "transaction_id": txn.id,
        "status": txn.status,
        "file_name": txn.file_name,
        "file_path": txn.file_path,
        "result_data": txn.result_data,
        "error_message": txn.error_message
    }
