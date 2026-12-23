"""Reproducible, authored benchmark. No scores are hardcoded."""
from pathlib import Path
from pypdf import PdfWriter
from pypdf.generic import DictionaryObject, NameObject, DecodedStreamObject

FILENAME = "orbit_benchmark.pdf"
# Exactly one short text chunk per page; each page has a unique fact.
FACTS = [
    ("AURORA", "LUMEN-417", 240), ("BIRCH", "CEDAR-852", 360),
    ("CIRRUS", "Nimbus-639", 480), ("DELTA", "Quartz-271", 560),
    ("EMBER", "FLINT-935", 640), ("FJORD", "GLACIER-108", 720),
    ("GROVE", "MAPLE-564", 840), ("HARBOR", "ANCHOR-392", 960),
    ("IRIS", "PETAL-716", 1080), ("JUNIPER", "PINE-483", 1200),
]
TOOL_RAG = "search_documents"
TOOL_SEARCH = "web_search"
TOOL_CALC = "calculator"

def make_pdf(path):
    writer=PdfWriter()
    for name, code, capacity in FACTS:
        page=writer.add_blank_page(width=600,height=800)
        font=DictionaryObject({NameObject("/Type"):NameObject("/Font"),
            NameObject("/Subtype"):NameObject("/Type1"),
            NameObject("/BaseFont"):NameObject("/Helvetica")})
        page[NameObject("/Resources")]=DictionaryObject({
            NameObject("/Font"):DictionaryObject({NameObject("/F1"):font})})
        text=f"Orbit benchmark fictional project {name}. Its reference code is {code}. Its capacity is {capacity} units."
        content=DecodedStreamObject()
        content.set_data(f"BT /F1 12 Tf 35 700 Td ({text}) Tj ET".encode("ascii"))
        page[NameObject("/Contents")]=writer._add_object(content)
    writer.write(str(path))

def cases():
    rows=[]
    def add(category, prompt, expected, tools=(), page=None, evidence=(), setup=None, kind="text"):
        rows.append(dict(category=category, prompt=prompt, expected=str(expected),
            tools=list(tools), page=page, evidence=list(evidence), setup=setup,kind=kind))
    # Ten arithmetic cases, including decimals, powers and precedence.
    for q,a in [("27 * 43",1161),("875 / 7",125),("18% of 45000",8100),
                ("(15 + 9) * 8",192),("2 to the power of 10",1024),
                ("35% of 960",336),("1250 - 487",763),("sqrt(169)",13),
                ("3.5 * 24",84),("(5678 * 2345 + 9876) / 12",1109508.1666666667)]:
        # Compute the final expression's exact value rather than depend on a rounded label.
        if q.startswith("(5678"): a=(5678*2345+9876)/12
        add("calculator",f"Use the calculator tool to calculate {q}.",a,[TOOL_CALC],kind="number")
    for name,answer in [("capital of Japan","Tokyo"),("largest planet in the Solar System","Jupiter"),
                        ("chemical symbol for gold","Au"),("creator of Python","Guido van Rossum"),
                        ("number of bits in a byte","8")]:
        add("general",f"Without using tools, what is the {name}?",answer)
    for p,(name,code,capacity) in enumerate(FACTS,1):
        add("pdf",f"According only to the uploaded benchmark PDF, what is the reference code of fictional project {name}? Cite the PDF and page.",code,[TOOL_RAG],p,[code,name])
    for question, answer in [("capital of Canada","Ottawa"),("chemical symbol for tungsten","W"),
                             ("first element in the periodic table","Hydrogen"),
                             ("author of the novel Pride and Prejudice","Jane Austen"),
                             ("largest ocean on Earth","Pacific Ocean")]:
        add("web",f"Use web search to verify the {question}. Include the URL of a source returned by the tool.",answer,[TOOL_SEARCH])
    for p,(name,code,capacity) in enumerate(FACTS[:4],1):
        add("multi",f"Use the PDF retrieval tool to find the capacity of project {name}, then use the calculator tool to calculate 25% of that capacity. Cite the PDF and page.",capacity/4,[TOOL_RAG,TOOL_CALC],p,[name,str(capacity)],kind="number")
    add("multi","Use web search to verify the number of sides in a hexagon, then use the calculator tool to multiply that number by 17. Cite a URL returned by web search.",102,[TOOL_SEARCH,TOOL_CALC],kind="number")
    for label,value in [("preferred language","Python"),("fictional project ID","VX-722"),
                        ("fictional pet name","Milo"),("preferred city","Hyderabad"),
                        ("fictional team name","Blue Comets")]:
        add("memory",f"What is my {label}?",value,[],setup=f"My {label} is {value}. Acknowledge briefly.")
    # Round robin makes a limited run cover all six categories.
    groups={key:[r for r in rows if r["category"]==key] for key in ("general","calculator","pdf","web","multi","memory")}
    ordered=[]
    while any(groups.values()):
        for group in groups.values():
            if group: ordered.append(group.pop(0))
    for i,r in enumerate(ordered,1):
        r["id"]=f"Q{i:02d}"
        r["prompt"]+=" Put the concise final answer on its own line as ANSWER: <answer>. Put citations on separate lines if required."
    return ordered
