"""Run the original Orbit API in-process with a real Gemini model.
No app source changes, no additional judge API, no user's existing data touched.
"""
import argparse
import csv
import json
import math
import os
import re
import statistics
import sys
import time
from collections import Counter
from datetime import datetime
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from benchmark import cases, make_pdf, FILENAME, TOOL_RAG, TOOL_SEARCH

def normalize(text):
    return re.sub(r"[^a-z0-9]+"," ",str(text).casefold()).strip()

def contains(text, term):
    t=normalize(term)
    return bool(t) and f" {t} " in f" {normalize(text)} "

def answer_line(answer):
    match=re.search(r"(?im)^\s*(?:[-*]\s*)?\**ANSWER\**\s*:\s*(.*)$",answer)
    if match: return match.group(1).strip().strip("*` ")
    # If the model ignored the format, grade the first nonempty line, not all prose.
    return next((line.strip().strip("*` ") for line in answer.splitlines() if line.strip()),"")

def correct_answer(row, answer):
    line=answer_line(answer)
    if row["kind"]=="number":
        # Only accept the first numeric value of the concise answer; an operand in
        # reasoning or a citation is not sufficient. Allow rounding to 2 decimals.
        value=re.search(r"[-+]?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?(?:[eE][-+]?\d+)?",line)
        if not value: return False
        try: return math.isclose(float(value.group().replace(",","")),float(row["expected"]),rel_tol=1e-8,abs_tol=0.011)
        except ValueError: return False
    return normalize(line)==normalize(row["expected"])

def source_urls(text):
    return set(x.rstrip(".,;)]}").strip() for x in re.findall(r'https?://[^\s<>"\]\[\\]+',text))

def tool_success(name, content):
    text=content.strip().lower()
    if name=="web_search":
        try: return any(r.get("href") for r in json.loads(content))
        except (ValueError,TypeError,AttributeError): return False
    if name=="calculator":
        try: return math.isfinite(float(content))
        except (ValueError,TypeError): return False
    if name=="search_documents":
        return text.startswith("[") and "page " in text
    return False

def pct(values):
    values=[v for v in values if v is not None]
    return {"percent":round(100*sum(values)/len(values),2) if values else None,
            "passed":sum(values),"total":len(values)}

class Capture:
    def __init__(self):
        self.reset()
    def reset(self):
        self.started=0
        self.first_token=None
        self.first_final=None
        self.results=[]
        self.queries=[]
    def record_event(self, kind, payload):
        now=time.perf_counter()
        if kind=="token" and payload.get("text","").strip():
            if self.first_token is None: self.first_token=now-self.started
            if self.first_final is None: self.first_final=now-self.started
        elif kind=="reset":
            self.first_final=None

def calculate_row(case, events, cap, latency, status):
    done=next((e for e in reversed(events) if e.get("type")=="done"),None)
    error=next((e.get("message","Unknown stream error") for e in events if e.get("type")=="error"),"")
    if not done and not error: error=f"HTTP {status}: response did not complete"
    answer=done.get("answer","") if done else ""
    actual=done.get("tools",[]) if done else [e.get("name","") for e in events if e.get("type")=="tool"]
    expected=set(case["tools"])
    successful={r["name"] for r in cap.results if r["success"]}
    answer_ok=bool(done) and correct_answer(case,answer)
    tool_ok=bool(done) and set(actual)==expected
    executed=bool(done) and expected.issubset(successful)
    pdf=case["page"] is not None
    # Benchmark PDF has exactly one relevant unique chunk (one chunk/page).
    # Use only the first actual retrieval call's top five BEFORE threshold filtering.
    retrieved=cap.queries[0] if cap.queries else []
    recall=any(x["page"]==case["page"] for x in retrieved) if pdf else None
    context="\n".join(r["content"] for r in cap.results if r["name"]==TOOL_RAG)
    evidence_ok=all(contains(context, x) for x in case["evidence"]) if pdf else None
    citation_ok=(bool(re.search(r"orbit_benchmark\.pdf\s*[,;:]?\s*page\s*"+str(case["page"])+r"\b",answer,re.I)) if pdf else None)
    web=TOOL_SEARCH in expected
    urls=set()
    for result in cap.results:
        if result["name"]==TOOL_SEARCH:
            try: urls.update(r.get("href","").rstrip("/") for r in json.loads(result["content"]) if r.get("href"))
            except (ValueError,TypeError,AttributeError): pass
    web_cite=bool({u.rstrip("/") for u in source_urls(answer)} & urls) if web else None
    return dict(id=case["id"],category=case["category"],question=case["prompt"],
        expected_answer=case["expected"],model_answer=answer,graded_answer=answer_line(answer),
        expected_tools=case["tools"],actual_tools=actual,tool_results=cap.results,
        retrieved_top5=retrieved,expected_page=case["page"],error=error,completed=bool(done),
        answer_correct=answer_ok,tool_selection_correct=tool_ok,required_tools_succeeded=executed if expected else None,
        recall_at_5=recall,correct_pdf_citation=citation_ok,web_source_returned=web_cite,
        grounded_pdf_answer=(answer_ok and evidence_ok and citation_ok) if pdf else None,
        multi_tool_success=(answer_ok and tool_ok and executed and (citation_ok if pdf else True) and (web_cite if web else True)) if case["category"]=="multi" else None,
        memory_correct=answer_ok if case["category"]=="memory" else None,
        elapsed_seconds=round(latency,4),
        first_visible_token_seconds=round(cap.first_token,4) if cap.first_token is not None else None,
        first_final_token_seconds=round(cap.first_final,4) if cap.first_final is not None else None)

def save_report(folder,rows,settings,planned):
    folder.mkdir(parents=True,exist_ok=True)
    if rows:
        with (folder/"results.csv").open("w",newline="",encoding="utf-8-sig") as f:
            w=csv.DictWriter(f,fieldnames=list(rows[0]))
            w.writeheader()
            for row in rows: w.writerow({k:json.dumps(v,ensure_ascii=False) if isinstance(v,(list,dict)) else v for k,v in row.items()})
    completed=[r for r in rows if r["completed"]]
    metrics={name:pct([r[key] for r in rows]) for name,key in [
        ("answer_accuracy","answer_correct"),("tool_selection_accuracy","tool_selection_correct"),
        ("required_tool_execution_rate","required_tools_succeeded"),("end_to_end_recall_at_5","recall_at_5"),
        ("pdf_citation_accuracy","correct_pdf_citation"),("grounded_pdf_answer_rate","grounded_pdf_answer"),
        ("web_source_match_rate","web_source_returned"),("multi_tool_success_rate","multi_tool_success"),
        ("memory_accuracy","memory_correct"),("request_completion_rate","completed")]}
    metrics["recall_at_5_when_retrieval_executed"]=pct([r["recall_at_5"] for r in rows if r["retrieved_top5"]])
    def timing(name):
        times=[r[name] for r in completed if r[name] is not None]
        return {"mean_seconds":round(statistics.mean(times),3) if times else None,
                "median_seconds":round(statistics.median(times),3) if times else None,
                "n":len(times)}
    timings={k:timing(k) for k in ("elapsed_seconds","first_visible_token_seconds","first_final_token_seconds")}
    report={"model":settings["model"],"embedding_mode":settings["embedding_mode"],"planned":planned,
        "attempted":len(rows),"completed":len(completed),"category_counts":dict(Counter(r["category"] for r in rows)),
        "metrics":metrics,"latency_completed_requests":timings,
        "notes":"Exact/normalized short-answer grading; manually review borderline cases. Failures count as incorrect in attempted denominators. PDF recall uses first actual query and one uniquely relevant page/chunk. Timing is in-process server-side, not browser or network latency."}
    (folder/"summary.json").write_text(json.dumps(report,indent=2),encoding="utf-8")
    lines=[f"Orbit live evaluation | {settings['model']} | {settings['embedding_mode']}",
           f"Planned {planned} | Attempted {len(rows)} | Completed {len(completed)}"]
    for k,v in metrics.items():
        lines.append(f"{k}: {v['percent']}% ({v['passed']}/{v['total']})" if v["total"] else f"{k}: not measured")
    for k,v in timings.items():
        lines.append(f"{k}: mean {v['mean_seconds']} s; median {v['median_seconds']} s (n={v['n']})" if v["n"] else f"{k}: not measured")
    (folder/"summary.txt").write_text("\n".join(lines)+"\n",encoding="utf-8")
    # A separate manual claim audit sheet: do not speculate about factual support.
    with (folder/"faithfulness_review.csv").open("w",newline="",encoding="utf-8-sig") as f:
        w=csv.writer(f);w.writerow(["id","answer","retrieval_evidence","supported_claims","total_claims"])
        for r in rows:
            if r["expected_page"] is not None and r["completed"]:
                w.writerow([r["id"],r["model_answer"],"\n".join(t["content"] for t in r["tool_results"] if t["name"]==TOOL_RAG),"",""])
    return lines

def main_run():
    parser=argparse.ArgumentParser()
    parser.add_argument("--limit",type=int,default=12,help="number of mixed cases; 40 is full benchmark")
    parser.add_argument("--delay",type=float,default=8,help="seconds between model requests")
    parser.add_argument("--category",choices=["all","general","calculator","pdf","web","multi","memory"],default="all")
    args=parser.parse_args()
    if args.limit<1 or args.delay<0: parser.error("limit must be positive and delay nonnegative")
    dataset=[x for x in cases() if args.category=="all" or x["category"]==args.category][:args.limit]
    folder=ROOT/"evaluation"/"reports"/datetime.now().strftime("%Y%m%d_%H%M%S_%f")
    folder.mkdir(parents=True)
    # Override data directory BEFORE importing the original backend config.
    os.environ["DATA_DIR"]=str(folder/"isolated_data")
    from fastapi.testclient import TestClient
    import main as app_module
    import graph as graph_module
    import rag
    import config
    from unittest.mock import patch
    if not config.GOOGLE_API_KEY:
        raise SystemExit("Missing GOOGLE_API_KEY. Set backend/.env first.")
    print(f"Model: {config.GEMINI_MODEL} | embeddings: {config.EMBEDDING_MODE} | {len(dataset)} planned cases",flush=True)
    cap=Capture()
    real_build=app_module.build_graph
    real_event=app_module.event
    real_collection=rag.collection

    class RecordedGraph:
        def __init__(self, inner): self.inner=inner
        def stream(self,*a,**kw):
            for mode,data in self.inner.stream(*a,**kw):
                if mode=="updates" and "tools" in data:
                    for result in data["tools"].get("messages",[]):
                        name=result.name or ""
                        content=graph_module.visible_text(result)
                        cap.results.append({"name":name,"content":content,"success":tool_success(name,content)})
                yield mode,data

    class RecordedCollection:
        def __init__(self,inner): self.inner=inner
        def __getattr__(self,key): return getattr(self.inner,key)
        def query(self,*a,**kw):
            result=self.inner.query(*a,**kw)
            cap.queries.append([{"id":i,"page":m["page"],"distance":d,"text":t}
                for i,m,d,t in zip(result["ids"][0],result["metadatas"][0],result["distances"][0],result["documents"][0])])
            return result

    def recorded_event(kind,**payload):
        cap.record_event(kind,payload)
        return real_event(kind,**payload)

    def run_turn(api,chat,prompt):
        cap.reset()
        cap.started=time.perf_counter()
        response=api.post(f"/api/chats/{chat}/stream",json={"message":prompt})
        elapsed=time.perf_counter()-cap.started
        events=[]
        if response.status_code==200:
            events=[json.loads(line) for line in response.text.splitlines() if line.strip()]
        else:
            events=[{"type":"error","message":str(response.json().get("detail",response.status_code))}]
        return events,elapsed,response.status_code

    headers={"X-Access-Token":config.APP_ACCESS_TOKEN}
    settings={"model":config.GEMINI_MODEL,"embedding_mode":config.EMBEDDING_MODE}
    rows=[]
    make_pdf(folder/FILENAME)
    with patch.object(app_module,"build_graph",side_effect=lambda chat_id:RecordedGraph(real_build(chat_id))), \
         patch.object(app_module,"event",side_effect=recorded_event), \
         patch.object(rag,"collection",side_effect=lambda chat_id:RecordedCollection(real_collection(chat_id))), \
         TestClient(app_module.app,headers=headers) as api:
        # Reuse a single indexed PDF snapshot by copying the exact chunks to
        # fresh per-case collections, avoiding previous-turn contamination.
        snapshot=None
        if any(case["page"] is not None for case in dataset):
            pdf_chat=api.post("/api/chats").json()["id"]
            with (folder/FILENAME).open("rb") as f:
                resp=api.post(f"/api/chats/{pdf_chat}/documents",files={"file":(FILENAME,f,"application/pdf")})
            if resp.status_code!=201:
                raise SystemExit(f"PDF benchmark indexing failed: {resp.status_code} {resp.text}")
            col=real_collection(pdf_chat)
            snapshot=col.get(include=["documents","metadatas","embeddings"])
            if len(snapshot["ids"])!=10 or len({m["page"] for m in snapshot["metadatas"]})!=10:
                raise SystemExit("Benchmark PDF did not produce exactly ten one-page chunks.")
        for case in dataset:
            chat=api.post("/api/chats").json()["id"]
            if case["page"] is not None:
                real_collection(chat).add(ids=snapshot["ids"],documents=snapshot["documents"],metadatas=snapshot["metadatas"],embeddings=snapshot["embeddings"])
            print(f"{case['id']} {case['category']} ...",flush=True)
            try:
                if case["setup"]:
                    pre,_,status=run_turn(api,chat,case["setup"])
                    if not any(e.get("type")=="done" for e in pre):
                        events,elapsed,status=pre,0,status
                        cap.reset()
                    else:
                        time.sleep(args.delay)
                        events,elapsed,status=run_turn(api,chat,case["prompt"])
                else:
                    events,elapsed,status=run_turn(api,chat,case["prompt"])
                row=calculate_row(case,events,cap,elapsed,status)
            except Exception as exc:
                row=calculate_row(case,[{"type":"error","message":type(exc).__name__}],cap,0,500)
                print("Evaluation request failed:",type(exc).__name__,flush=True)
            rows.append(row)
            save_report(folder,rows,settings,len(dataset))
            print("  answer:", "PASS" if row["answer_correct"] else "FAIL",
                "| tool routing:", "PASS" if row["tool_selection_correct"] else "FAIL",
                "| seconds:",row["elapsed_seconds"],"|",row["error"],flush=True)
            # Stop early on account/quota issues; never silently count unrun tests.
            if any(x in row["error"].lower() for x in ("quota","access denied","model unavailable","api key")):
                print("Stopped due to provider configuration/quota. Partial report saved.",flush=True)
                break
            if len(rows)<len(dataset): time.sleep(args.delay)
    for line in save_report(folder,rows,settings,len(dataset)): print(line)
    print("Reports saved in:",folder)

if __name__=="__main__":
    main_run()
