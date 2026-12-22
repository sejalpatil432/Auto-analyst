import re
import sqlite3
import sys

import pandas as pd

# Usage: python sql/run_sql.py cleaned.csv sql/queries.sql
csv_path = sys.argv[1] if len(sys.argv) > 1 else "cleaned.csv"
sql_path = sys.argv[2] if len(sys.argv) > 2 else "sql/queries.sql"

df = pd.read_csv(csv_path)
df.columns = [re.sub(r"\W+", "_", c.strip()).lower() for c in df.columns]  # "Sub-Category" -> sub_category

con = sqlite3.connect(":memory:")
df.to_sql("sales", con, index=False)
print("Table 'sales' loaded:", len(df), "rows. Columns:", ", ".join(df.columns))

pd.set_option("display.width", 200)
pd.set_option("display.max_rows", 100)

number = 0
for chunk in open(sql_path, encoding="utf-8").read().split(";"):
    lines = [ln for ln in chunk.strip().splitlines() if ln.strip()]
    if not lines or all(ln.strip().startswith("--") for ln in lines):
        continue
    number += 1
    title = next((ln for ln in lines if ln.strip().startswith("--")), f"-- Query {number}")
    print(f"\n=== {number}. {title.strip('- ').strip()} ===")
    try:
        print(pd.read_sql(chunk, con).to_string(index=False))
    except Exception as e:
        print("Error:", e)