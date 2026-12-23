"""SQLite-backed chat threads, storing only successfully completed turns."""
import json
import sqlite3
from contextlib import contextmanager
from uuid import uuid4
from config import DATA_DIR

DB = DATA_DIR / "chat.sqlite3"

@contextmanager
def connection():
    conn = sqlite3.connect(DB, timeout=15)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    try:
        with conn:
            yield conn
    finally:
        conn.close()

def init():
    with connection() as c:
        c.executescript("""
        CREATE TABLE IF NOT EXISTS chats (
            id TEXT PRIMARY KEY, title TEXT NOT NULL,
            updated TEXT DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now'))
        );
        CREATE TABLE IF NOT EXISTS messages (
            id INTEGER PRIMARY KEY, chat_id TEXT NOT NULL REFERENCES chats(id) ON DELETE CASCADE,
            role TEXT NOT NULL, content TEXT NOT NULL, tools TEXT NOT NULL DEFAULT '[]'
        );
        """)

def create_chat():
    chat_id = uuid4().hex
    with connection() as c:
        c.execute("INSERT INTO chats(id,title) VALUES (?,?)", (chat_id,"New conversation"))
    return {"id": chat_id, "title": "New conversation"}

def list_chats():
    with connection() as c:
        return [dict(r) for r in c.execute("SELECT * FROM chats ORDER BY updated DESC")]

def exists(chat_id):
    with connection() as c:
        return c.execute("SELECT 1 FROM chats WHERE id=?", (chat_id,)).fetchone() is not None

def history(chat_id):
    with connection() as c:
        rows = c.execute("SELECT id,role,content,tools FROM messages WHERE chat_id=? ORDER BY id", (chat_id,)).fetchall()
    return [dict(r) | {"tools": json.loads(r["tools"])} for r in rows]

def save_turn(chat_id, question, answer, tools):
    with connection() as c:
        first = c.execute("SELECT 1 FROM messages WHERE chat_id=? LIMIT 1", (chat_id,)).fetchone() is None
        c.executemany("INSERT INTO messages(chat_id,role,content,tools) VALUES (?,?,?,?)",
                      [(chat_id,"user",question,"[]"), (chat_id,"assistant",answer,json.dumps(tools))])
        if first:
            c.execute("UPDATE chats SET title=? WHERE id=?", (" ".join(question.split())[:65],chat_id))
        c.execute("UPDATE chats SET updated=strftime('%Y-%m-%dT%H:%M:%fZ','now') WHERE id=?", (chat_id,))

def delete_chat(chat_id):
    with connection() as c:
        c.execute("DELETE FROM chats WHERE id=?", (chat_id,))
