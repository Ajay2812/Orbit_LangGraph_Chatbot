"""Per-thread Chroma collections with page-level citations."""
import io
from functools import lru_cache
from uuid import uuid4
from pathlib import Path
from pypdf import PdfReader
from config import DATA_DIR, EMBEDDING_MODE
from embeddings import hash_vectors

MAX_BYTES = 10*1024*1024
MAX_PAGES = 100
MAX_CHUNKS = 500
MAX_TOTAL_CHUNKS = 1500

@lru_cache(maxsize=1)
def client():
    import chromadb
    return chromadb.PersistentClient(path=str(DATA_DIR/"chroma"))

@lru_cache(maxsize=1)
def semantic_embedder():
    from chromadb.utils.embedding_functions import DefaultEmbeddingFunction
    return DefaultEmbeddingFunction()

def embed(texts):
    if EMBEDDING_MODE=="hash":
        return hash_vectors(texts)
    return [list(map(float,v)) for v in semantic_embedder()(texts)]

def collection(chat_id):
    return client().get_or_create_collection(
        name=f"chat_{chat_id}_{EMBEDDING_MODE}", embedding_function=None,
        metadata={"hnsw:space":"cosine"})

def split_text(text, size=1000, overlap=150):
    text=" ".join(text.split())
    return [text[i:i+size] for i in range(0,len(text),size-overlap)
            if text[i:i+size].strip() and (i==0 or len(text)-i>overlap)]

def ingest(chat_id, filename, data):
    if len(data)>MAX_BYTES or not data.startswith(b"%PDF-"):
        raise ValueError("Upload a valid PDF no larger than 10 MB.")
    reader=PdfReader(io.BytesIO(data))
    if reader.is_encrypted:
        raise ValueError("Password-protected PDFs are not supported.")
    if len(reader.pages)>MAX_PAGES:
        raise ValueError("PDF must contain at most 100 pages.")
    filename=Path(filename.replace("\\","/")).name[:160]
    doc_id=uuid4().hex
    texts, metas=[],[]
    for page_no,page in enumerate(reader.pages,1):
        for chunk in split_text(page.extract_text() or ""):
            texts.append(chunk)
            metas.append({"doc_id":doc_id,"filename":filename,"page":page_no})
            if len(texts)>MAX_CHUNKS:
                raise ValueError("PDF contains too much extractable text.")
    if not texts:
        raise ValueError("No text found. Scanned PDFs require OCR before uploading.")
    col=collection(chat_id)
    if col.count()+len(texts)>MAX_TOTAL_CHUNKS:
        raise ValueError("This chat's document index is full.")
    try:
        for i in range(0,len(texts),32):
            batch=texts[i:i+32]
            col.add(ids=[f"{doc_id}_{j}" for j in range(i,i+len(batch))],
                    documents=batch, metadatas=metas[i:i+32], embeddings=embed(batch))
    except Exception:
        col.delete(where={"doc_id":doc_id})
        raise
    return {"id":doc_id,"filename":filename,"chunks":len(texts)}

def documents(chat_id):
    items=collection(chat_id).get(include=["metadatas"])["metadatas"]
    docs={}
    for m in items:
        d=docs.setdefault(m["doc_id"],{"id":m["doc_id"],"filename":m["filename"],"chunks":0})
        d["chunks"]+=1
    return list(docs.values())

def remove_document(chat_id, doc_id):
    collection(chat_id).delete(where={"doc_id":doc_id})

def delete_collection(chat_id):
    # No collection creation is necessary when deleting an empty thread.
    for mode in ("semantic","hash"):
        name=f"chat_{chat_id}_{mode}"
        try:
            client().delete_collection(name)
        except ValueError:
            pass
        except Exception as exc:
            if type(exc).__name__ != "NotFoundError":
                raise

def retrieve(chat_id, query, k=5):
    col=collection(chat_id)
    count=col.count()
    if not count:
        return "No documents indexed for this conversation."
    result=col.query(query_embeddings=embed([query[:2000]]),n_results=min(k,count),
                     include=["documents","metadatas","distances"])
    excerpts=[]
    for text,meta,distance in zip(result["documents"][0],result["metadatas"][0],result["distances"][0]):
        if distance < (0.95 if EMBEDDING_MODE=="hash" else 0.85):
            excerpts.append(f'[{meta["filename"]}, page {meta["page"]}]\n{text}')
    return "\n\n".join(excerpts) or "No relevant excerpts found; do not invent a document-based answer."
