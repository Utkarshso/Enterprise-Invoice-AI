import os
from contextlib import asynccontextmanager
from fastapi import FastAPI, Depends, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy.orm import Session
from sqlalchemy import desc
from .database import get_db, Transaction, engine, Base, wait_for_database
from apscheduler.schedulers.background import BackgroundScheduler
import smtplib
from email.mime.text import MIMEText
import logging
from datetime import datetime, timedelta

# Wait for Postgres to be ready before creating tables.
wait_for_database()
Base.metadata.create_all(bind=engine)

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# Scheduler configuration
scheduler = BackgroundScheduler()

def detect_anomalies_job():
    """
    Scheduled job: Fetch recent completed transactions, detect anomalies using dummy logic (or LLM via API)
    and send alerts if necessary.
    """
    logger.info("Running AI Auditor scheduled scan...")
    # Normally we get a separate DB session here
    from .database import SessionLocal
    db = SessionLocal()
    try:
        # Get transactions from the last 24 hours that are completed
        yesterday = datetime.utcnow() - timedelta(days=1)
        recent_txns = db.query(Transaction).filter(
            Transaction.status == "COMPLETED",
            Transaction.updated_at >= yesterday
        ).all()
        
        anomalies_found = []
        for txn in recent_txns:
            # Dummy anomaly detection: checking if total_amount > 50000 
            if txn.result_data:
                total = txn.result_data.get("total_amount", 0)
                if total and float(total) > 50000:
                    anomalies_found.append({
                        "txn_id": txn.id,
                        "file": txn.file_name,
                        "total": total
                    })
        
        if anomalies_found:
            send_alert_email(anomalies_found)
    finally:
        db.close()

def send_alert_email(anomalies):
    # Dummy Email Sender Function
    # Reads from env vars for SMTP settings
    smtp_server = os.getenv("SMTP_SERVER", "smtp.example.com")
    smtp_port = int(os.getenv("SMTP_PORT", "587"))
    smtp_user = os.getenv("SMTP_USER", "")
    smtp_pass = os.getenv("SMTP_PASSWORD", "")
    
    if not smtp_user:
        logger.warning(f"SMTP configuration missing, skipping alert for {len(anomalies)} anomalies.")
        return

    logger.info(f"Sending anomaly alert for {len(anomalies)} transactions.")
    try:
        msg = MIMEText(f"AI Auditor detected {len(anomalies)} possible anomalous invoices:\\n{anomalies}")
        msg['Subject'] = 'AI Auditor Alert: High Value / Anomalous Invoices'
        msg['From'] = 'auditor@example.com'
        msg['To'] = 'finance@example.com'

        with smtplib.SMTP(smtp_server, smtp_port) as server:
            server.starttls()
            server.login(smtp_user, smtp_pass)
            server.send_message(msg)
    except Exception as e:
        logger.error(f"Failed to send email: {e}")

@asynccontextmanager
async def lifespan(app: FastAPI):
    # Start scheduler
    scheduler.add_job(detect_anomalies_job, 'interval', minutes=60) # Run every hour (or end of day)
    scheduler.start()
    yield
    scheduler.shutdown()

app = FastAPI(title="AI Auditor & Reporting Service", lifespan=lifespan)

# Enable CORS for frontend
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

@app.get("/generate-report")
def generate_report(days: int = 7, db: Session = Depends(get_db)):
    """
    On-Demand API exposing endpoints allowing user portal to request custom analyses
    """
    cutoff = datetime.utcnow() - timedelta(days=days)
    txns = db.query(Transaction).filter(
        Transaction.status == "COMPLETED",
        Transaction.created_at >= cutoff
    ).order_by(desc(Transaction.created_at)).all()

    report_data = []
    total_processed = 0
    total_amount = 0.0

    for txn in txns:
        if txn.result_data:
            total_processed += 1
            total = txn.result_data.get("total_amount")
            if total:
                total_amount += float(total)
            report_data.append({
                "invoice_number": txn.result_data.get("invoice_number"),
                "vendor_name": txn.result_data.get("vendor_name"),
                "total_amount": total,
                "file_name": txn.file_name,
                "processed_date": txn.updated_at
            })

    return {
        "status": "success",
        "period_days": days,
        "summary": {
            "total_invoices": total_processed,
            "total_spend": total_amount
        },
        "details": report_data
    }
