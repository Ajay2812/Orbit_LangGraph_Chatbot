from contextlib import asynccontextmanager, contextmanager
import hmac
import json
import logging
import threading
from pathlib import Path
from typing import Annotated
from fastapi import FastAPI, Depends, Header, HTTPException, UploadFile, File
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, StringConstraints
from config import APP_ACCESS_TOKEN, GOOGLE_API_KEY, GEMINI_MODEL, CORS_ORIGINS, EMBEDDING_MODE
import memory
import rag
from graph import build_graph, input_messages, visible_text

log=logging.getLogger(__name__)
# A single in-flight mutation protects the local databases and limits quota/CPU.
busy=threading.Lock()

@asynccontextmanager
async def lifespan(app):
    memory.init()
    yield

app=FastAPI(title="Orbit Agent API",lifespan=lifespan)
app.add_middleware(CORSMiddleware,allow_origins=CORS_ORIGINS,
                   allow_credentials=False,allow_methods=["GET","POST","DELETE"],
                   allow_headers=["Content-Type","X-Access-Token"])

def authorize(x_access_token: Annotated[str|None,Header()]=None):
    if APP_ACCESS_TOKEN and not hmac.compare_digest(x_access_token or "",APP_ACCESS_TOKEN):
        raise HTTPException(401,"Incorrect or missing access token.")

def require_chat(chat_id):
    if not memory.exists(chat_id):
        raise HTTPException(404,"Conversation not found.")

@contextmanager
def mutation():
    if not busy.acquire(blocking=False):
        raise HTTPException(409,"Another operation is running. Try again shortly.")
    try: yield
    finally: busy.release()

auth=[Depends(authorize)]

@app.get("/api/health")
def health():
    return {"status":"ok","auth_required":bool(APP_ACCESS_TOKEN)}

@app.get("/api/config",dependencies=auth)
def config():
    return {"model":GEMINI_MODEL,"configured":bool(GOOGLE_API_KEY),"embedding_mode":EMBEDDING_MODE}

@app.get("/api/chats",dependencies=auth)
def chats():
    return memory.list_chats()

@app.post("/api/chats",dependencies=auth,status_code=201)
def new_chat():
    with mutation(): return memory.create_chat()

@app.get("/api/chats/{chat_id}/messages",dependencies=auth)
def messages(chat_id:str):
    require_chat(chat_id)
    return memory.history(chat_id)

@app.delete("/api/chats/{chat_id}",dependencies=auth)
def delete_chat(chat_id:str):
    with mutation():
        require_chat(chat_id)
        rag.delete_collection(chat_id)
        memory.delete_chat(chat_id)
    return {"deleted":True}

@app.get("/api/chats/{chat_id}/documents",dependencies=auth)
def list_documents(chat_id:str):
    require_chat(chat_id)
    return rag.documents(chat_id)

@app.post("/api/chats/{chat_id}/documents",dependencies=auth,status_code=201)
def upload(chat_id:str,file:UploadFile=File(...)):
    with mutation():
        require_chat(chat_id)
        if not (file.filename or "").lower().endswith(".pdf"):
            raise HTTPException(400,"Only PDF files are supported.")
        data=file.file.read(rag.MAX_BYTES+1)
        if len(data)>rag.MAX_BYTES: raise HTTPException(413,"PDF must be at most 10 MB.")
        try:
            return rag.ingest(chat_id,file.filename,data)
        except ValueError as exc:
            raise HTTPException(400,str(exc)) from exc
        except Exception as exc:
            log.warning("PDF indexing failed: %s",type(exc).__name__)
            raise HTTPException(422,"Could not index this PDF. Check the file and embedding setup.") from exc

@app.delete("/api/chats/{chat_id}/documents/{doc_id}",dependencies=auth)
def delete_document(chat_id:str,doc_id:str):
    with mutation():
        require_chat(chat_id)
        if not any(d["id"]==doc_id for d in rag.documents(chat_id)):
            raise HTTPException(404,"Document not found.")
        rag.remove_document(chat_id,doc_id)
        return {"deleted":True}

class ChatRequest(BaseModel):
    message: Annotated[str,StringConstraints(strip_whitespace=True,min_length=1,max_length=8000)]

def event(kind,**payload):
    return json.dumps({"type":kind,**payload},ensure_ascii=False)+"\n"

def generate(chat_id,question):
    if not busy.acquire(blocking=False):
        yield event("error",message="Another operation is running. Please try again.")
        return
    try:
        require_chat(chat_id)
        graph=build_graph(chat_id)
        answer=""
        tools=[]
        yield event("status",message="Thinking")
        for mode,data in graph.stream({"messages":input_messages(memory.history(chat_id),question)},
                                      config={"recursion_limit":12},stream_mode=["messages","updates"]):
            if mode=="messages":
                chunk,meta=data
                if meta.get("langgraph_node")=="agent":
                    token=visible_text(chunk)
                    if token: yield event("token",text=token)
            elif mode=="updates":
                if "agent" in data:
                    msg=data["agent"]["messages"][-1]
                    if msg.tool_calls:
                        # Intermediate assistant prose isn't the final response.
                        yield event("reset")
                        for call in msg.tool_calls:
                            name=call["name"]
                            tools.append(name)
                            yield event("tool",name=name)
                    else:
                        answer=visible_text(msg)
                if "tools" in data:
                    yield event("status",message="Reviewing tool results")
        if not answer.strip():
            raise RuntimeError("Empty answer")
        memory.save_turn(chat_id,question,answer,tools)
        yield event("done",answer=answer,tools=tools)
    except Exception as exc:
        log.warning("Chat failed: %s",type(exc).__name__)
        msg=str(exc).lower()
        if "429" in msg or "resource_exhausted" in msg:
            detail="Gemini quota exhausted. Wait and retry; no paid fallback is configured."
        elif "403" in msg or "permission_denied" in msg or "api_key" in msg or "401" in msg:
            detail="Gemini access denied. Check the server API key and free-tier eligibility."
        elif "404" in msg or "not_found" in msg:
            detail="Gemini model unavailable. Check GEMINI_MODEL in AI Studio."
        else:
            detail="The agent could not complete this turn. Please retry or check the server logs."
        yield event("error",message=detail)
    finally:
        busy.release()

@app.post("/api/chats/{chat_id}/stream",dependencies=auth)
def stream(chat_id:str,body:ChatRequest):
    require_chat(chat_id)
    if not GOOGLE_API_KEY:
        raise HTTPException(503,"Set GOOGLE_API_KEY in backend/.env and restart the server.")
    return StreamingResponse(generate(chat_id,body.message),media_type="application/x-ndjson",
                             headers={"Cache-Control":"no-cache","X-Accel-Buffering":"no"})

# Docker deployment serves the production React build on the same origin.
static=Path(__file__).with_name("static")
if static.is_dir():
    app.mount("/",StaticFiles(directory=static,html=True),name="frontend")
