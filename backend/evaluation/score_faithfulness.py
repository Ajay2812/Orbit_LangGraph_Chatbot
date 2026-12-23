"""Score human-reviewed factual claims, without another LLM or paid evaluator."""
import argparse
import csv
import json
from pathlib import Path

p=argparse.ArgumentParser()
p.add_argument("review_csv",type=Path)
args=p.parse_args()
supported=total=reviewed=skipped=0
with args.review_csv.open(encoding="utf-8-sig",newline="") as f:
    for row in csv.DictReader(f):
        a,b=row["supported_claims"].strip(),row["total_claims"].strip()
        if not a or not b:
            skipped+=1
            continue
        try: a,b=int(a),int(b)
        except ValueError: raise SystemExit(f"{row['id']}: counts must be integers")
        if not 0<=a<=b or b<1:
            raise SystemExit(f"{row['id']}: require 0 <= supported <= total, total > 0")
        supported+=a;total+=b;reviewed+=1
report={"reviewed_answers":reviewed,"unreviewed_answers":skipped,"supported_claims":supported,
        "total_claims":total,"faithfulness_percent":round(100*supported/total,2) if total else None,
        "unsupported_claim_rate_percent":round(100*(total-supported)/total,2) if total else None}
path=args.review_csv.with_name("faithfulness_summary.json")
path.write_text(json.dumps(report,indent=2),encoding="utf-8")
print(json.dumps(report,indent=2))
print("Saved",path)
