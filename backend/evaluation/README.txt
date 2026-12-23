ORBIT — LIVE PROJECT EVALUATION
===============================
This is an add-on for the original Orbit LangGraph chatbot (React/FastAPI).
It does NOT contain any fabricated results. It runs the original FastAPI
application in-process, calls your configured real Gemini model, uses the
real LangGraph tools and Chroma database and records actual outputs.

SET UP ON WINDOWS
1. Extract the ZIP. Copy the entire evaluation folder into your EXISTING
   agentic-chatbot/backend folder. Do not replace any current source files.
   Expected path: backend/evaluation/evaluate.py.
2. Stop the normal FastAPI server temporarily to avoid competing for Gemini
   quota. The evaluation runs the API in another process automatically.
   Frontend can stay open; it is not needed for evaluation.
3. In PowerShell:
       cd backend
       .\.venv\Scripts\Activate.ps1
       python -m pip install httpx
   Run cd backend only if you are currently at the project root.
   httpx may already be installed; it is the only extra requirement if needed.
4. Ensure backend/.env contains your existing GOOGLE_API_KEY and valid
   GEMINI_MODEL. Keep the project on the free tier; this script never adds
   billing, never switches providers and never automatically changes models.
5. Run:
       python evaluation/evaluate.py --limit 12 --delay 10
   This selects 12 mixed cases across the six categories.
6. To generate a bigger benchmark:
       python evaluation/evaluate.py --limit 40 --delay 15
   The full benchmark has 40 scored questions, 5 additional memory setup
   turns, and potentially several Gemini calls per question due to tools.
   Free-tier limits may require smaller category batches on different days:
       python evaluation/evaluate.py --category pdf --limit 10 --delay 15
   The script stops on recognized quota/access/model errors and keeps partial
   results. Do not present partial results as a full 40-question evaluation.

WHAT IS MEASURED?
- Answer accuracy: normalized exact match on the requested ANSWER line
  (numbers accept rounding to 2 decimals). Strict short-answer tests only.
  Check results.csv for formatting errors/other acceptable answers; document
  any manual regrading instead of changing the denominator.
- Tool selection accuracy: actual set of LangGraph tool calls equals expected
  set; direct and multi-tool cases included. Duplicate calls don't change set.
- Required tool execution rate: all expected tools returned usable results.
- Recall@5: one known relevant chunk per PDF question. Reported recall counts
  the first real retrieval call's top 5 before distance filtering. Missing tool
  calls count as zero in end-to-end Recall@5. A second conditional metric
  measures only cases where retrieval actually ran. With one relevant chunk,
  this is also the hit rate; it is not general multi-chunk retrieval recall.
- PDF citation accuracy: correct benchmark filename and page in response.
- Grounded PDF answer rate: reference answer correct, expected evidence found
  in actual returned context, and correct page citation. This is a narrow
  automated grounding check, NOT general claim-level faithfulness.
- Web source match: response includes a URL returned by the search tool;
  it does not prove the webpage content supports all claims. Web questions
  use stable facts rather than unverified future/current facts.
- Multi-tool success: correct answer, expected tool set, successful tools and
  required PDF or web citations where applicable.
- Memory accuracy: actual preceding user message stored by the API, followed
  by a recall prompt in that conversation.
- Request completion: done event received.
- Mean and median time to first visible token, first final-response token,
  and full response time (seconds): in-process request timing excludes browser
  and network transport; excludes failed requests from latency summaries.
- Runtime exceptions and rate-limit errors are recorded, not replaced with
  sample values. Attempted failures count as incorrect in accuracy measures.

REPORTS
Every run creates evaluation/reports/YYYYMMDD_HHMMSS_.../
   summary.txt       readable totals, measured rates and latency
   summary.json      machine-readable results and denominators
   results.csv       actual answer, tools, evidence, retrieval, error per test
   faithfulness_review.csv   blank claim counts for optional independent review
   orbit_benchmark.pdf       synthetic ten-page reference used in evaluation
   isolated_data/           separate benchmark SQLite and Chroma files

The model and embedding mode come from your existing .env. The script
temporarily overrides DATA_DIR inside its own process, so your normal
SQLite/Chroma databases and previously uploaded PDFs are not touched.
Initial semantic embedding download/indexing can be slow. Use your normal
embedding mode for meaningful comparison; hash and semantic results are
not interchangeable. The benchmark has fictional project facts; it does
not publish private user PDF content. The Gemini key is not written to reports.

FAITHFULNESS / UNSUPPORTED CLAIM RATE (OPTIONAL)
Open faithfulness_review.csv in Excel. For each document response,
read its retrieved evidence, count the total factual claims and count only
claims actually supported by that evidence. Enter both integers, save the CSV,
then run:
   python evaluation/score_faithfulness.py "evaluation/reports/THE_RUN/faithfulness_review.csv"
This reports weighted supported claims / total claims and the unsupported
claim rate. Blank rows are skipped. Unsupported does not necessarily mean
factually false. Manually reviewing the evidence avoids using an additional
Gemini judge and avoids misrepresenting a narrow automated score.

RESUME
After the run, use only the numbers from summary.txt. Example wording:
"Evaluated a LangGraph-based agentic chatbot on [attempted] benchmark queries,
achieving [actual]% tool-routing accuracy, [actual]% short-answer accuracy and
[actual]% PDF Recall@5, with mean in-process latency of [actual] seconds."
Include the PDF-only denominator and embedding model if mentioning recall.
This benchmark is a small synthetic evaluation, not a general benchmark
against all possible questions or proof of superiority over conventional RAG.
No baseline or comparative improvement is claimed without a separate test.

VERIFICATION OF THIS ADD-ON
The evaluator was run against the original FastAPI/LangGraph/Chroma code
with a test-double model for three cases (general, calculator and PDF).
The capture, grading, citation/recall checks and CSV/JSON reports passed.
This validates the evaluation machinery only, not live Gemini performance.
Actual metrics require your own live free-tier key and run.
