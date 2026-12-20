import re
import pandas as pd
import plotly.express as px
import streamlit as st

st.set_page_config(page_title="Automated Data Analyst", layout="wide")
st.title("Automated Data Analyst")

def words(name):
    name = re.sub(r"([a-z])([A-Z])", r"\1 \2", str(name)).lower()
    return set(re.split(r"[^a-z]+", name))

def clean(df):
    log = []
    df = df.dropna(how="all").dropna(axis=1, how="all").copy()
    for col in df.select_dtypes(exclude=["number", "datetime", "bool"]):
        df[col] = df[col].map(lambda x: (x.strip() or None) if isinstance(x, str) else x)
        text = df[col].dropna().astype(str)
        if words(col) & {"id", "code", "phone", "zip", "pin"} or text.str.match(r"0\d").any():
            continue
        nums = pd.to_numeric(text.str.replace(r"[,₹$€£\s]", "", regex=True), errors="coerce")
        if len(text) and nums.notna().all():
            df[col] = nums
            log.append(f"Converted '{col}' from text to number")
    dupes = df.duplicated().sum()
    if dupes:
        df = df.drop_duplicates()
        log.append(f"Removed {dupes} duplicate rows")
    return df, log

def detect_role(s):
    w = words(s.name)
    if w & {"id", "code", "phone", "zip", "pin"}:
        return "id"
    if "year" in w:
        return "category"
    if pd.api.types.is_numeric_dtype(s):
        return "number"
    parsed = pd.to_datetime(s, errors="coerce", format="mixed")
    if parsed.notna().sum() > 0.8 * s.notna().sum():
        return "date"
    if s.nunique() <= max(20, 0.05 * len(s)):
        return "category"
    return "text"

file = st.file_uploader("Upload a dataset", type=["csv", "xlsx"])
if not file:
    st.stop()

if file.name.lower().endswith(".xlsx"):
    raw = pd.read_excel(file)
else:
    try:
        raw = pd.read_csv(file)
    except UnicodeDecodeError:
        file.seek(0)
        raw = pd.read_csv(file, encoding="latin-1")

df, log = clean(raw)

st.subheader("Cleaning report")
st.write(f"Rows: {len(raw)} before, {len(df)} after")
for item in log:
    st.write("•", item)
st.dataframe(df.head())
st.write("Missing values")
st.dataframe(df.isna().sum().rename("missing"))

options = ["number", "category", "date", "id", "text"]
roles = {}
with st.sidebar:
    st.header("Column roles")
    for col in df.columns:
        roles[col] = st.selectbox(str(col), options,
                                  index=options.index(detect_role(df[col])), key=f"role_{col}")
    dayfirst = st.checkbox("Dates are day-first (DD/MM/YYYY)", value=True)

by_role = {r: [c for c in df.columns if roles[c] == r] for r in options}

for col in by_role["date"]:
    df[col] = pd.to_datetime(df[col], errors="coerce", format="mixed", dayfirst=dayfirst)
for col in by_role["number"]:
    df[col] = pd.to_numeric(df[col], errors="coerce")

with st.sidebar:
    st.header("Filters")
    for col in by_role["category"]:
        picked = st.multiselect(str(col), df[col].dropna().unique(), key=f"filter_{col}")
        if picked:
            df = df[df[col].isin(picked)]

if df.empty:
    st.warning("No data matches these filters.")
    st.stop()

st.subheader("Dashboard")
st.metric("Total rows", f"{len(df):,}")
if not by_role["number"]:
    st.info("No number columns found, so only the row count is shown.")

metric = how = None
if by_role["number"]:
    metric = st.selectbox("Measure", by_role["number"])
    average = words(metric) & {"age", "price", "rate", "discount", "score", "marks", "percent", "rating"}
    how = st.radio("Calculation", ["sum", "mean"], index=1 if average else 0,
                   horizontal=True, key=f"how_{metric}")

    a, b, c = st.columns(3)
    a.metric(f"{how.title()} of {metric}", f"{df[metric].agg(how):,.2f}")
    b.metric("Highest", f"{df[metric].max():,.2f}")
    c.metric("Lowest", f"{df[metric].min():,.2f}")
    st.caption(f"Formula: {how}({metric}) over the filtered rows. Blank values are skipped.")

    st.plotly_chart(px.histogram(df, x=metric, title=f"Distribution of {metric}"))

    if by_role["date"]:
        date = st.selectbox("Date column", by_role["date"])
        trend = df.dropna(subset=[date]).groupby(df[date].dt.to_period("M"))[metric].agg(how)
        trend.index = trend.index.astype(str)
        st.plotly_chart(px.line(x=trend.index, y=trend.values, markers=True,
                                labels={"x": "Month", "y": metric}, title="Monthly trend"))
        st.caption("The first or last month may be incomplete.")

for col in by_role["category"]:
    if metric:
        data = df.groupby(col)[metric].agg(how)
    else:
        data = df[col].value_counts()
    data = data.sort_values(ascending=False).head(10)
    if data.empty:
        continue
    label = metric or "Rows"
    st.plotly_chart(px.bar(x=data.index.astype(str), y=data.values,
                           labels={"x": col, "y": label}, title=f"{label} by {col}"))
    st.write(f"**Insight:** '{data.index[0]}' is highest for {col} ({data.iloc[0]:,.2f}).")

st.download_button("Download cleaned data", df.to_csv(index=False), "cleaned.csv")