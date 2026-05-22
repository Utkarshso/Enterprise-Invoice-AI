import json
import os
import re
import uuid
from io import BytesIO
from collections import Counter
from pathlib import Path
from typing import List, Dict, Any

import requests
from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from pypdf import PdfReader
from pydantic import BaseModel, Field
from dotenv import load_dotenv

load_dotenv(dotenv_path=Path(__file__).resolve().parents[2] / ".env")

app = FastAPI(title="PDF RAG Service")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

DATA_DIR = Path(os.getenv("RAG_DATA_DIR", "/app/data"))
DATA_DIR.mkdir(parents=True, exist_ok=True)
INDEX_FILE = DATA_DIR / "documents.json"
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "").strip()
GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-1.5-flash")
GEMINI_MODEL_FALLBACKS = [
    GEMINI_MODEL,
    "gemini-2.0-flash",
    "gemini-2.0-flash-lite",
    "gemini-1.5-flash-latest",
    "gemini-1.5-flash-002",
    "gemini-1.5-pro-latest",
    "gemini-1.5-pro-002",
]


class QuestionRequest(BaseModel):
    document_id: str = Field(..., description="Uploaded document identifier")
    question: str = Field(..., min_length=1)


class SourceChunk(BaseModel):
    page: int
    chunk_index: int
    score: float
    snippet: str


class AskResponse(BaseModel):
    document_id: str
    answer: str
    sources: List[SourceChunk]


class IndexFileRequest(BaseModel):
    file_path: str = Field(..., description="Path to a PDF that has already been uploaded for OCR")
    filename: str | None = None


def load_index() -> Dict[str, Any]:
    if INDEX_FILE.exists():
        return json.loads(INDEX_FILE.read_text(encoding="utf-8"))
    return {"documents": {}}


def save_index(index: Dict[str, Any]) -> None:
    INDEX_FILE.write_text(json.dumps(index, indent=2), encoding="utf-8")


def chunk_text(text: str, chunk_size: int = 900, overlap: int = 150) -> List[str]:
    words = re.split(r"\s+", text.strip())
    if not words:
        return []

    chunks = []
    step = max(chunk_size - overlap, 200)
    for start in range(0, len(words), step):
        chunk = " ".join(words[start : start + chunk_size]).strip()
        if chunk:
            chunks.append(chunk)
    return chunks


def extract_pdf_text(uploaded_bytes: bytes) -> List[Dict[str, Any]]:
    reader = PdfReader(BytesIO(uploaded_bytes))
    pages = []
    for page_number, page in enumerate(reader.pages, start=1):
        page_text = page.extract_text() or ""
        pages.append({"page": page_number, "text": page_text})
    return pages


def tokenize(text: str) -> List[str]:
    return [token.lower() for token in re.findall(r"[a-zA-Z0-9]+", text)]


# Lightweight retrieval so you can get a working RAG flow without extra infra.
def rank_chunks(question: str, chunks: List[Dict[str, Any]], top_k: int = 4) -> List[Dict[str, Any]]:
    question_tokens = Counter(tokenize(question))
    scored: List[Dict[str, Any]] = []
    for chunk in chunks:
        chunk_tokens = Counter(tokenize(chunk["text"]))
        overlap_score = sum((question_tokens & chunk_tokens).values())
        length_bonus = min(len(chunk["text"]) / 1000.0, 1.0)
        score = overlap_score + length_bonus
        scored.append({**chunk, "score": score})

    scored.sort(key=lambda item: item["score"], reverse=True)
    return scored[:top_k]


def build_context(chunks: List[Dict[str, Any]]) -> str:
    parts = []
    for item in chunks:
        parts.append(f"[Page {item['page']} | Chunk {item['chunk_index']}] {item['text']}")
    return "\n\n".join(parts)


def gemini_answer(question: str, context: str) -> str:
    if not GEMINI_API_KEY:
        raise HTTPException(status_code=500, detail="GEMINI_API_KEY is missing in the root .env file")

    payload = {
        "contents": [
            {
                "role": "user",
                "parts": [
                    {
                        "text": (
                            "You are a document question-answering assistant. Answer only from the provided context. "
                            "If the answer is not present, say you do not know. Include short citations like [Page 1].\n\n"
                            f"Context:\n{context}\n\nQuestion: {question}"
                        )
                    }
                ],
            }
        ],
        "generationConfig": {"temperature": 0.2, "maxOutputTokens": 512},
    }

    last_error = None
    for model_name in dict.fromkeys(GEMINI_MODEL_FALLBACKS):
        api_url = f"https://generativelanguage.googleapis.com/v1beta/models/{model_name}:generateContent"
        response = requests.post(
            f"{api_url}?key={GEMINI_API_KEY}",
            json=payload,
            timeout=90,
        )

        if response.status_code == 404:
            last_error = f"Model '{model_name}' was not found or is not enabled for this API key."
            continue

        if not response.ok:
            last_error = f"{model_name}: HTTP {response.status_code} - {response.text[:1000]}"
            continue

        data = response.json()
        candidates = data.get("candidates", [])
        if not candidates:
            last_error = "Gemini returned no candidates."
            continue

        parts = candidates[0].get("content", {}).get("parts", [])
        answer = " ".join(part.get("text", "") for part in parts).strip()
        if answer:
            return answer

        last_error = "Gemini returned an empty answer."

    raise HTTPException(
        status_code=502,
        detail=f"Gemini could not answer the question. Last error: {last_error}",
    )


@app.post("/upload")
async def upload_document(file: UploadFile = File(...)):
    if not file.filename.lower().endswith(".pdf"):
        raise HTTPException(status_code=400, detail="Only PDF files are supported for RAG upload")

    document_id = str(uuid.uuid4())
    raw_bytes = await file.read()
    reader = PdfReader(BytesIO(raw_bytes))

    index = load_index()
    doc_chunks: List[Dict[str, Any]] = []

    for page_number, page in enumerate(reader.pages, start=1):
        page_text = page.extract_text() or ""
        if not page_text.strip():
            continue
        for chunk_index, chunk in enumerate(chunk_text(page_text), start=1):
            doc_chunks.append({
                "page": page_number,
                "chunk_index": chunk_index,
                "text": chunk,
            })

    index["documents"][document_id] = {
        "filename": file.filename,
        "chunks": doc_chunks,
    }
    save_index(index)

    return {
        "document_id": document_id,
        "filename": file.filename,
        "pages_indexed": len(reader.pages),
        "chunks_indexed": len(doc_chunks),
    }


@app.post("/index-file")
async def index_file(payload: IndexFileRequest):
    file_path = Path(payload.file_path)
    if not file_path.exists():
        raise HTTPException(status_code=404, detail=f"File not found at {payload.file_path}")
    if file_path.suffix.lower() != ".pdf":
        raise HTTPException(status_code=400, detail="Only PDF files can be indexed")

    document_id = str(uuid.uuid4())
    raw_bytes = file_path.read_bytes()
    reader = PdfReader(BytesIO(raw_bytes))

    index = load_index()
    doc_chunks: List[Dict[str, Any]] = []

    for page_number, page in enumerate(reader.pages, start=1):
        page_text = page.extract_text() or ""
        if not page_text.strip():
            continue
        for chunk_index, chunk in enumerate(chunk_text(page_text), start=1):
            doc_chunks.append({
                "page": page_number,
                "chunk_index": chunk_index,
                "text": chunk,
            })

    index["documents"][document_id] = {
        "filename": payload.filename or file_path.name,
        "source_file_path": str(file_path),
        "chunks": doc_chunks,
    }
    save_index(index)

    return {
        "document_id": document_id,
        "filename": payload.filename or file_path.name,
        "source_file_path": str(file_path),
        "pages_indexed": len(reader.pages),
        "chunks_indexed": len(doc_chunks),
    }


@app.post("/ask", response_model=AskResponse)
def ask_question(payload: QuestionRequest):
    index = load_index()
    document = index.get("documents", {}).get(payload.document_id)
    if not document:
        raise HTTPException(status_code=404, detail="Document not found. Upload the PDF first.")

    ranked = rank_chunks(payload.question, document.get("chunks", []), top_k=4)
    if not ranked:
        raise HTTPException(status_code=404, detail="No text was extracted from this PDF")

    context = build_context(ranked)
    answer = gemini_answer(payload.question, context)

    return {
        "document_id": payload.document_id,
        "answer": answer,
        "sources": [
            {
                "page": item["page"],
                "chunk_index": item["chunk_index"],
                "score": round(float(item["score"]), 3),
                "snippet": item["text"][:300],
            }
            for item in ranked
        ],
    }
