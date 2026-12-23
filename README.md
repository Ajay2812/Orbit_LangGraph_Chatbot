# Orbit – Agentic AI Chatbot

Orbit is a full-stack Agentic AI chatbot built using React, FastAPI,
LangGraph, and Gemini. Unlike traditional RAG systems, Orbit dynamically
selects and executes tools for document retrieval, web search, and
mathematical computation based on user queries.

## Features

- Dynamic tool selection using LangGraph
- PDF-based question answering using ChromaDB
- Web search using DDGS
- Mathematical calculation tool
- Persistent conversation memory using SQLite
- Real-time response streaming
- Automated performance evaluation

## Tech Stack

- Frontend: React.js, CSS
- Backend: Python, FastAPI
- Agent Framework: LangGraph
- LLM: Google Gemini
- Vector Database: ChromaDB
- Embeddings: MiniLM
- Database: SQLite
- Web Search: DDGS

## Performance Metrics

Evaluated using 40 benchmark queries across six categories.

| Metric | Result |
|---|---:|
| Retrieval Recall@5 | 100% (14/14) |
| PDF Citation Accuracy | 100% (14/14) |
| Grounded PDF Answer Rate | 100% (14/14) |
| Multi-Tool Success Rate | 100% (5/5) |
| Conversation Memory Accuracy | 100% (5/5) |
| Web Source Match Rate | 66.67% (4/6) |
| Request Completion Rate | 97.5% (39/40) |
| Average Response Latency | 8.57 seconds |

Results are based on a controlled synthetic PDF benchmark
and live Gemini API requests. Latency is measured in-process.

## Installation and Setup

### Backend

cd backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python -m pip install tokenizers==0.22.1

Create a `.env` file inside the backend folder:

```env
GOOGLE_API_KEY=your_api_key
GEMINI_MODEL=gemini-3.5-flash-lite
EMBEDDING_MODE=semantic
```

Generate a Gemini API key at https://aistudio.google.com/apikey.

Start the backend:

uvicorn main:app --reload --port 8000

### Frontend

cd frontend
npm install
npm run dev

Open http://localhost:5173.

## Performance Evaluation

Stop the backend server and run the following commands
from the backend folder with the virtual environment activated:

python -m pip install httpx
python evaluation/evaluate.py --limit 40 --delay 15

Evaluation reports are generated in `backend/evaluation/reports/`.