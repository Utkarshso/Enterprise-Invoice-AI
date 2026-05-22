# Enterprise-Invoice-Processing

A microservices-based intelligent invoice processing system that combines OCR, AI-powered audit analysis, and RAG-based document Q&A capabilities.

## 🌟 Features

- **Automated Invoice Processing**: Upload PDFs or images and automatically extract invoice fields using OCR
- **AI Audit Reports**: Generate comprehensive spend analytics and anomaly detection reports
- **Intelligent PDF Q&A**: Ask natural language questions about your invoices using RAG and Gemini AI
- **Real-time Processing**: Asynchronous processing with live status updates
- **Microservices Architecture**: Scalable, containerized services with clear separation of concerns

## 🏗️ Architecture

The platform consists of four main services orchestrated via Docker Compose:

```
┌─────────────┐
│   React UI  │ :5173
└──────┬──────┘
       │
       ├──────────────┬──────────────┬──────────────┐
       │              │              │              │
       ▼              ▼              ▼              ▼
┌─────────────┐ ┌──────────┐ ┌──────────┐ ┌──────────┐
│  Ingestion  │ │  Audit   │ │   RAG    │ │PostgreSQL│
│  Service    │ │  Service │ │  Service │ │          │
│   :8000     │ │  :8001   │ │  :8002   │ │  :5432   │
└──────┬──────┘ └────┬─────┘ └────┬─────┘ └──────────┘
       │             │            │
       │             │            └─── Gemini API
       │             │
       ├─────────────┴────────────────┐
       │                              │
       ▼                              ▼
┌─────────────┐              ┌──────────────┐
│    Redis    │              │  OCR Worker  │
│   (Celery)  │◄────────────►│  (Celery)    │
│    :6379    │              │ PaddleOCR    │
└─────────────┘              └──────────────┘
```

### Service Breakdown

#### 1. **Ingestion Service** (`/ingestion-service`)
- Accepts file uploads (PDF, PNG, JPG, JPEG)
- Stores files and creates transaction records in PostgreSQL
- Queues OCR tasks via Redis/Celery
- Provides status polling endpoint

#### 2. **OCR Worker** (`/ocr-service`)
- Consumes Celery tasks from Redis
- Performs OCR using PaddleOCR (CPU mode)
- Extracts invoice fields via regex patterns:
  - Invoice number, date, vendor name
  - GST number, PO number
  - Tax amount, total amount, currency
- Updates transaction status in the database

#### 3. **Audit Service** (`/audit-service`)
- Generates spend analytics and summary reports
- Scheduled anomaly detection using APScheduler
- Email alert capabilities for detected anomalies
- Transaction history queries

#### 4. **RAG Service** (`/rag-service`)
- Indexes uploaded PDFs with chunking
- Stores chunk metadata in local JSON index
- Retrieves relevant context for user queries
- Generates answers using Gemini API with source citations

#### 5. **Frontend** (`/frontend`)
- React + Vite + TailwindCSS
- Three main tabs:
  - **Upload & Process**: File upload with live preview and status tracking
  - **AI Audit Reports**: Analytics dashboard and anomaly reports
  - **Ask PDF**: Natural language Q&A interface

## 🚀 Getting Started

### Prerequisites

- Docker & Docker Compose
- Gemini API key ([Get one here](https://ai.google.dev/))

### Installation

1. **Clone the repository**
   ```bash
   git clone https://github.com/yourusername/invoice-processing-platform.git
   cd invoice-processing-platform
   ```

2. **Configure environment variables**
   
   Create a `.env` file in the root directory:
   ```env
   GEMINI_API_KEY=your_gemini_api_key_here
   GEMINI_MODEL=gemini-1.5-flash
   ```

3. **Start the platform**
   ```bash
   docker-compose up --build
   ```

4. **Access the application**
   
   Open your browser and navigate to:
   ```
   http://localhost:5173
   ```

## 📋 Usage

### Processing an Invoice

1. Navigate to the **Upload & Process** tab
2. Select a PDF or image file containing an invoice
3. Click **Upload & Process**
4. Monitor the real-time status updates
5. View extracted invoice fields once processing completes

### Generating Audit Reports

1. Switch to the **AI Audit Reports** tab
2. Click **Generate Report**
3. View spend analytics, transaction summaries, and detected anomalies

### Asking Questions

1. Go to the **Ask PDF** tab
2. Type a natural language question about your uploaded invoices
3. Receive AI-generated answers with source citations

## 🛠️ Technology Stack

| Component | Technology |
|-----------|-----------|
| **Frontend** | React, Vite, TailwindCSS |
| **Backend APIs** | FastAPI |
| **OCR Engine** | PaddleOCR, Pillow, NumPy |
| **Task Queue** | Celery, Redis |
| **Database** | PostgreSQL, SQLAlchemy |
| **AI/ML** | Google Gemini API |
| **Scheduling** | APScheduler |
| **Containerization** | Docker, Docker Compose |

## 📊 Data Flow

```
1. User uploads PDF/image → Frontend
2. File stored → Ingestion Service → Database record created
3. OCR task queued → Redis/Celery
4. OCR Worker processes file → PaddleOCR extraction
5. Fields parsed → Transaction updated (COMPLETED/FAILED)
6. PDF indexed → RAG Service (chunking + metadata)
7. User asks question → RAG retrieves context → Gemini generates answer
8. Audit queries → Analytics & anomaly detection → Reports generated
```

## 🔧 Configuration

### OCR Service Settings
Located in `ocr-service/app/config.py`:
- GPU mode: Currently disabled (`use_gpu=False`)
- Supported formats: PDF, PNG, JPG, JPEG

### Docker Compose Services
- **PostgreSQL**: Port 5432
- **Redis**: Port 6379
- **Ingestion API**: Port 8000
- **Audit API**: Port 8001
- **RAG API**: Port 8002
- **Frontend**: Port 5173

### Shared Storage
All services access uploaded files via Docker volume mounting to ensure the OCR worker and RAG service can process the same files.

## 📁 Project Structure

```
.
├── frontend/                 # React application
│   └── src/
│       └── App.jsx          # Main UI with three tabs
├── ingestion-service/       # File upload & transaction management
│   └── app/
│       └── main.py
├── ocr-service/             # OCR processing worker
│   ├── app/
│   │   ├── worker.py        # Celery worker
│   │   ├── services/
│   │   │   └── ocr_service.py
│   │   └── invoice_parser.py
│   └── config.py
├── audit-service/           # Analytics & reporting
│   └── app/
│       └── main.py
├── rag-service/             # PDF Q&A with RAG
│   └── app/
│       └── main.py
├── docker-compose.yml       # Service orchestration
└── .env                     # Environment configuration
```

## 🐛 Known Issues

- Docker Compose shows a deprecation warning about the `version` field (does not affect functionality)
- OCR currently runs on CPU only; GPU acceleration not yet implemented

## 🤝 Contributing

Contributions are welcome! Please feel free to submit a Pull Request.

1. Fork the repository
2. Create your feature branch (`git checkout -b feature/AmazingFeature`)
3. Commit your changes (`git commit -m 'Add some AmazingFeature'`)
4. Push to the branch (`git push origin feature/AmazingFeature`)
5. Open a Pull Request

## 📝 License

This project is licensed under the MIT License - see the [LICENSE](LICENSE) file for details.

## 🙏 Acknowledgments

- PaddleOCR for OCR capabilities
- Google Gemini for AI-powered insights
- FastAPI for the robust backend framework
- The open-source community


⭐ If you found this project helpful, please consider giving it a star!
