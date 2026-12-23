"""Offline end-to-end API + real LangGraph and Chroma, with a mock Gemini model."""
import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from fastapi.testclient import TestClient
from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage, AIMessageChunk, ToolMessage
from langchain_core.outputs import ChatGeneration, ChatGenerationChunk, ChatResult
from pypdf import PdfWriter
from pypdf.generic import DictionaryObject, NameObject, DecodedStreamObject
import main
import memory
import rag
import graph

class MockGemini(BaseChatModel):
    @property
    def _llm_type(self): return "offline-mock"
    def bind_tools(self, tools, **kwargs): return self
    def _generate(self,messages,stop=None,run_manager=None,**kwargs):
        if isinstance(messages[-1],ToolMessage):
            reply=AIMessage(content="The answer is "+messages[-1].content)
        else:
            reply=AIMessage(content="",tool_calls=[{"name":"calculator","args":{"expression":"18*450"},"id":"call_1"}])
        return ChatResult(generations=[ChatGeneration(message=reply)])

    def _stream(self,messages,stop=None,run_manager=None,**kwargs):
        if isinstance(messages[-1],ToolMessage):
            for token in ["The answer is ",messages[-1].content]:
                yield ChatGenerationChunk(message=AIMessageChunk(content=token))
        else:
            yield ChatGenerationChunk(message=AIMessageChunk(content="",tool_call_chunks=[
                {"name":"calculator","args":'{"expression":"18*450"}',"id":"call_1","index":0}
            ]))

def example_pdf():
    writer=PdfWriter()
    page=writer.add_blank_page(width=600,height=800)
    font=DictionaryObject({NameObject("/Type"):NameObject("/Font"),
                           NameObject("/Subtype"):NameObject("/Type1"),
                           NameObject("/BaseFont"):NameObject("/Helvetica")})
    page[NameObject("/Resources")]=DictionaryObject({
        NameObject("/Font"):DictionaryObject({NameObject("/F1"):font})
    })
    contents=DecodedStreamObject()
    contents.set_data(b"BT /F1 16 Tf 40 700 Td (Project ORBIT deadline is 18 July.) Tj ET")
    page[NameObject("/Contents")]=writer._add_object(contents)
    output=io.BytesIO()
    writer.write(output)
    return output.getvalue()

class IntegrationTests(unittest.TestCase):
    def test_chat_and_rag(self):
        with tempfile.TemporaryDirectory() as temp, \
             patch.object(memory,"DB",Path(temp)/"chat.db"), \
             patch.object(rag,"DATA_DIR",Path(temp)), \
             patch.object(rag,"EMBEDDING_MODE","hash"), \
             patch.object(main,"GOOGLE_API_KEY","offline-test"), \
             patch.object(main,"APP_ACCESS_TOKEN","test-token"), \
             patch.object(main,"build_graph",side_effect=lambda chat_id:graph.build_graph(chat_id,MockGemini())):
            rag.client.cache_clear()
            try:
                with TestClient(main.app,headers={"X-Access-Token":"test-token"}) as api:
                    self.assertEqual(api.get("/api/health").status_code,200)
                    self.assertEqual(api.get("/api/chats",headers={"X-Access-Token":"wrong"}).status_code,401)
                    chat=api.post("/api/chats").json()["id"]
                    other=api.post("/api/chats").json()["id"]
                    upload=api.post(f"/api/chats/{chat}/documents",files={"file":("deadline.pdf",example_pdf(),"application/pdf")})
                    self.assertEqual(upload.status_code,201,upload.text)
                    doc=upload.json()["id"]
                    self.assertIn("18 July",rag.retrieve(chat,"ORBIT deadline"))
                    self.assertEqual(api.get(f"/api/chats/{other}/documents").json(),[])
                    response=api.post(f"/api/chats/{chat}/stream",json={"message":"Calculate 18*450"})
                    events=[json.loads(line) for line in response.text.splitlines()]
                    self.assertTrue(any(e["type"]=="token" for e in events),events)
                    self.assertIn("calculator",[e["name"] for e in events if e["type"]=="tool"])
                    self.assertEqual(events[-1]["type"],"done",events)
                    self.assertIn("8100",events[-1]["answer"])
                    history=api.get(f"/api/chats/{chat}/messages").json()
                    self.assertEqual(len(history),2)
                    self.assertEqual(history[-1]["tools"],["calculator"])
                    self.assertEqual(api.delete(f"/api/chats/{chat}/documents/{doc}").status_code,200)
                    self.assertEqual(api.get(f"/api/chats/{chat}/documents").json(),[])
                    self.assertEqual(api.delete(f"/api/chats/{chat}").status_code,200)
                    self.assertEqual(api.get(f"/api/chats/{chat}/messages").status_code,404)
            finally:
                rag.client.cache_clear()

if __name__=="__main__": unittest.main()
