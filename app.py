import csv
import html
import io
import re
import numpy as np
import pandas as pd
import plotly.express as px
import streamlit as st

st.set_page_config(page_title="Automated Data Analyst", layout="wide")
st.title("Automated Data Analyst")

figs = []      # charts collected for the downloadable report
kpis = []      # (label, value) pairs for the report
insights = []  # plain-text insights for the report
used_labels = {}  # how often each insight type has been used on this page

ID_WORDS = {"id", "code", "phone", "zip", "pin", "sku", "uid", "serial", "sno", "roll",
            "invoice", "ref", "reference"}
NA_TEXT = {"n/a", "na", "nan", "null", "none", "-", "--", "nil", "missing", "?"}
AVERAGE_WORDS = {"age", "price", "rate", "discount", "score", "marks", "mark", "percent",
                 "percentage", "rating", "salary", "experience", "attendance", "balance",
                 "temp", "temperature", "humidity", "pressure", "ratio", "margin", "level",
                 "weight", "height", "grade", "gpa", "unit", "per", "average", "avg"}
ADDITIVE_WORDS = {"sales", "revenue", "amount", "profit", "cost", "spend", "income",
                  "quantity", "qty", "units", "orders", "sessions", "visits", "clicks",
                  "views", "conversions", "stock", "bill", "fee", "fees", "expense",
                  "expenses", "payment", "payments", "total", "count", "items", "volume",
                  "impressions"}
LIKELY_MEASURES = ["sales", "revenue", "amount", "profit", "salary", "income", "total", "cost",
                   "bill", "spend", "price", "marks", "score", "rating"]
RATIO_BASES = {"profit": ({"sales", "revenue"}, "Margin"),
               "conversions": ({"sessions", "visits", "clicks"}, "Conversion rate"),
               "orders": ({"visits", "sessions"}, "Order rate"),
               "clicks": ({"impressions", "views"}, "Click rate")}


def show(fig):
    st.plotly_chart(fig)
    figs.append(fig)


def words(name):
    name = re.sub(r"([a-z])([A-Z])", r"\1 \2", str(name)).lower()
    return set(re.split(r"[^a-z]+", name))


def fmt(x):
    return f"{x:,.2f}" if abs(x) < 1000 else f"{x:,.0f}"


def safe(d):
    """Make a table safe to display (mixed text and numbers in one column)."""
    d = d.copy()
    for c in d.select_dtypes("object"):
        if d[c].dropna().map(type).nunique() > 1:
            d[c] = d[c].astype(str)
    return d


def read_csv_any(source):
    """Read a CSV/TSV from an upload or a path, guessing encoding and separator."""
    if hasattr(source, "seek"):
        source.seek(0)
        data = source.read()
    else:
        with open(source, "rb") as f:
            data = f.read()
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = data.decode("latin-1")
    try:
        sep = csv.Sniffer().sniff(text[:5000], delimiters=",;\t|").delimiter
    except csv.Error:
        sep = ","
    return pd.read_csv(io.StringIO(text), sep=sep)


def fix_header(df):
    """If the real header sits below title rows, move it up."""
    unnamed = sum(str(c).startswith("Unnamed") for c in df.columns)
    if unnamed >= max(1, len(df.columns) // 2):
        for i in range(min(10, len(df))):
            row = df.iloc[i]
            if row.notna().mean() >= 0.6:
                out = df.iloc[i + 1:].copy()
                out.columns = [str(c).strip() if pd.notna(c) else f"Column {j + 1}"
                               for j, c in enumerate(row)]
                return out.reset_index(drop=True)
    return df


def unique_names(cols):
    seen, out = {}, []
    for c in cols:
        c = str(c).strip() or "Column"
        if c in seen:
            seen[c] += 1
            c = f"{c} ({seen[c]})"
        else:
            seen[c] = 0
        out.append(c)
    return out


def prepare(raw):
    raw = fix_header(raw)
    raw.columns = unique_names(raw.columns)
    return raw.infer_objects()


def time_unit(series):
    """Choose day / month / quarter / year depending on how long the data runs."""
    d = series.dropna()
    span = (d.max() - d.min()).days if len(d) else 0
    if span <= 45:
        return "D", "day", "daily"
    if span <= 800:
        return "M", "month", "monthly"
    if span <= 365 * 6:
        return "Q", "quarter", "quarterly"
    return "Y", "year", "yearly"


def make_trend(data, date, metric, how, freq):
    return data.dropna(subset=[date]).groupby(data[date].dt.to_period(freq))[metric].agg(how)


# ---------- Cleaning and role detection ----------
def clean(df):
    log = []
    df = df.dropna(how="all").dropna(axis=1, how="all").copy()
    for col in df.columns:
        if pd.api.types.is_bool_dtype(df[col]):
            df[col] = df[col].astype(str)

    def tidy(x):
        if isinstance(x, (bool, np.bool_)):
            return str(x)
        if isinstance(x, str):
            x = x.strip()
            if not x or x.lower() in NA_TEXT:
                return None
        return x

    for col in df.select_dtypes(exclude=["number", "datetime", "bool"]):
        before = df[col].isna().sum()
        df[col] = df[col].map(tidy)
        found = int(df[col].isna().sum() - before)
        if found > 0:
            log.append(f"Treated {found} blank-like value(s) such as 'N/A' or '-' as missing in '{col}'")
        text = df[col].dropna().astype(str)
        if text.empty:
            continue
        if words(col) & ID_WORDS or text.str.match(r"0\d").any() or text.str.fullmatch(r"\d{7,}").all():
            continue
        if text.nunique() > text.str.lower().nunique():
            common = text.groupby(text.str.lower()).agg(lambda s: s.value_counts().index[0])
            df[col] = df[col].map(lambda x: common[x.lower()] if isinstance(x, str) else x)
            log.append(f"Merged text that differed only by capital letters in '{col}'")
        cleaned = (text.str.replace(r"^\((.*)\)$", r"-\1", regex=True)
                       .str.replace(r"[,₹$€£%\s]", "", regex=True))
        nums = pd.to_numeric(cleaned, errors="coerce")
        if nums.notna().mean() >= 0.95:
            lost = int(nums.isna().sum())
            df[col] = nums
            msg = f"Converted '{col}' from text to number"
            if lost:
                msg += f" ({lost} value(s) could not be read and were left blank)"
            log.append(msg)
    dupes = df.duplicated().sum()
    if dupes:
        df = df.drop_duplicates()
        log.append(f"Removed {dupes} duplicate rows")
    return df, log


def detect_role(s):
    w = words(s.name)
    if w & ID_WORDS:
        return "id"
    if pd.api.types.is_bool_dtype(s):
        return "category"
    if pd.api.types.is_datetime64_any_dtype(s):
        return "date"
    if "year" in w:
        return "category"
    if pd.api.types.is_numeric_dtype(s):
        x = s.dropna()
        if (len(x) >= 20 and (x % 1 == 0).all() and x.nunique() == len(x)
                and x.max() - x.min() + 1 == len(x)):
            return "id"  # 1, 2, 3 ... serial numbers
        return "number"
    sample = s.dropna().astype(str).head(300)
    if sample.empty:
        return "text"
    if sample.str.contains(r"\d").mean() > 0.8:
        parsed = pd.to_datetime(sample, errors="coerce", format="mixed")
        if parsed.notna().mean() > 0.8:
            return "date"
    if s.nunique() <= min(max(20, 0.05 * len(s)), 50):
        return "category"
    return "text"


# ---------- Insight rules ----------
# Each insight type is a "candidate" with a score; the most notable one is shown.
# The candidates depend on the measure (sum, average, profit) and on the column.
MONTHS = ["", "January", "February", "March", "April", "May", "June", "July",
          "August", "September", "October", "November", "December"]


def category_insight(data, col, metric, how, num_cols):
    if metric is None:
        counts = data[col].value_counts()
        if counts.empty:
            return None
        return (f"**{col} · Most common:** '{counts.index[0]}' appears in "
                f"{counts.iloc[0] / counts.sum():.0%} of rows, out of {len(counts)} distinct values.")
    g = data.groupby(col)[metric].agg(how).dropna().sort_values(ascending=False)
    n = len(g)
    if n < 2:
        return None
    top, bot = g.index[0], g.index[-1]
    cands = []  # (score, label, text)

    # Loss-making groups
    neg = g[g < 0]
    if len(neg):
        names = ", ".join(f"'{i}' ({fmt(v)})" for i, v in list(neg.items())[:3])
        verb = "is" if len(neg) == 1 else "are"
        text = f"{names} {verb} below zero for {how} {metric}."
        if how == "sum" and len(neg) < n:
            rest = n - len(neg)
            who = "The other value reaches" if rest == 1 else f"The other {rest} values together reach"
            text += f" {who} {fmt(g[g >= 0].sum())}."
        cands.append((10, "Below zero", text))

    # Ratio to a related column (profit / sales, conversions / sessions, ...)
    for key, (bases, label) in RATIO_BASES.items():
        if key in words(metric):
            comp = next((c for c in num_cols if c != metric and words(c) & bases), None)
            valid = data.dropna(subset=[metric, comp]) if comp else None
            if comp and valid[comp].sum():
                gp = valid.groupby(col)[metric].sum()
                gs = valid.groupby(col)[comp].sum().replace(0, float("nan"))
                ratio_by = (gp / gs).dropna()
                overall = valid[metric].sum() / valid[comp].sum()
                show_pct = abs(overall) <= 1
                f = (lambda r: f"{r:.1%}") if show_pct else (lambda r: f"{r:,.2f}")
                spread = ratio_by.max() - ratio_by.min()
                if len(ratio_by) >= 2 and spread >= (0.02 if show_pct else 0.05 * abs(overall)):
                    cands.append((5, label,
                                  f"{metric} / {comp} is best for '{ratio_by.idxmax()}' "
                                  f"({f(ratio_by.max())}) and weakest for '{ratio_by.idxmin()}' "
                                  f"({f(ratio_by.min())}), against {f(overall)} overall."))
            break

    # Totals: concentration or even spread
    nonneg = g.min() >= 0 and g.sum() > 0
    if how == "sum" and nonneg and n >= 3:
        share = g.iloc[0] / g.sum()
        ratio = share * n
        rows_share = (data[col] == top).sum() / max(data[col].notna().sum(), 1)
        if ratio >= 1.8:
            if rows_share and abs(share / rows_share - 1) < 0.15:
                cands.append((ratio + 0.5, "Mostly volume",
                              f"'{top}' brings {share:.0%} of total {metric}, but it is also "
                              f"{rows_share:.0%} of all rows, so its share mainly reflects how "
                              f"common it is."))
            else:
                cands.append((ratio + 1, "Concentration",
                              f"'{top}' alone brings {share:.0%} of total {metric} from only "
                              f"{rows_share:.0%} of rows."))
        elif ratio < 1.3:
            cands.append((2.5, "Evenly spread",
                          f"no single value dominates: the largest, '{top}', holds only "
                          f"{share:.0%} of total {metric} across {n} values."))
        if n > 5:
            top3 = g.iloc[:3].sum() / g.sum()
            if top3 >= 0.7:
                cands.append((3, "Top-heavy",
                              f"just 3 of {n} values make up {top3:.0%} of total {metric}."))

    # Volume versus value
    if how == "sum" and n >= 3:
        avg = data.groupby(col)[metric].mean().dropna()
        if len(avg) and avg.idxmax() != top:
            cands.append((3.5, "Volume vs value",
                          f"'{top}' leads in total {metric}, but '{avg.idxmax()}' has the "
                          f"highest average per row ({fmt(avg.max())})."))

    # Averages: compare each group with the overall average
    if how == "mean":
        overall = data[metric].mean()
        if overall:
            dev = (g - overall) / abs(overall)
            if dev.abs().max() >= 0.10:
                hi, lo = dev.idxmax(), dev.idxmin()
                cands.append((1 + 6 * dev.abs().max(), "Versus average",
                              f"'{hi}' averages {fmt(g[hi])} ({dev[hi]:+.0%} against the overall "
                              f"average of {fmt(overall)}), while '{lo}' is {dev[lo]:+.0%} "
                              f"({fmt(g[lo])})."))
            else:
                cands.append((1.2, "No real difference",
                              f"every value stays within 10% of the overall average "
                              f"({fmt(overall)}), so {col} does not explain {metric} much."))

    # Big gap between best and worst
    if g.iloc[-1] > 0 and g.iloc[0] / g.iloc[-1] >= 2:
        cands.append((1.5, "Wide gap",
                      f"'{top}' ({fmt(g.iloc[0])}) is {g.iloc[0] / g.iloc[-1]:.1f}x "
                      f"'{bot}' ({fmt(g.iloc[-1])})."))

    # Fallback
    gap = (g.iloc[0] - g.iloc[-1]) / abs(g.iloc[0]) if g.iloc[0] else 0
    note = " The gap is under 5%, so treat them as about equal." if gap < 0.05 else ""
    cands.append((0.5, "Ranking",
                  f"'{top}' ranks first ({fmt(g.iloc[0])}) and '{bot}' last ({fmt(g.iloc[-1])}).{note}"))

    # Prefer a type not yet used for another column, so the insights do not all read alike
    _, label, text = max(cands, key=lambda c: c[0] - 1.5 * used_labels.get(c[1], 0))
    used_labels[label] = used_labels.get(label, 0) + 1
    return f"**{col} · {label}:** {text}"


def date_insights(data, date, metric, how, freq, unit, adj):
    trend = make_trend(data, date, metric, how, freq)
    out = []
    if len(trend) < 4:
        return out
    half = len(trend) // 2
    first, second = trend.iloc[:half].mean(), trend.iloc[half:].mean()
    ends = (f"Best {unit}: {trend.idxmax()} ({fmt(trend.max())}); "
            f"weakest: {trend.idxmin()} ({fmt(trend.min())}).")
    if first and first * second > 0:
        change = (second - first) / abs(first)
        direction = "flat" if abs(change) < 0.05 else ("rising" if change > 0 else "falling")
        out.append(f"**{date} · Trend:** {adj} {metric} is {direction} "
                   f"({change:+.0%} from the first half of the period to the second). {ends}")
    elif first != second:
        out.append(f"**{date} · Trend:** {adj} {metric} moves from {fmt(first)} on average in the "
                   f"first half of the period to {fmt(second)} in the second (values cross zero, "
                   f"so no percentage is given). {ends}")
    if freq == "M" and len(trend) >= 18:
        by_month = trend.groupby(trend.index.month).mean()
        if by_month.max() != by_month.min():
            out.append(f"**{date} · Seasonality:** {metric} tends to peak in "
                       f"{MONTHS[by_month.idxmax()]} ({fmt(by_month.max())} on average per month) "
                       f"and dip in {MONTHS[by_month.idxmin()]} ({fmt(by_month.min())}).")
    return out


def measure_insight(data, metric, how):
    s = data[metric].dropna()
    if len(s) < 5 or s.nunique() < 2:
        return None
    parts = []
    mean, med = s.mean(), s.median()
    if how == "sum" and (s >= 0).all() and s.sum() > 0 and len(s) >= 20:
        k = max(1, round(len(s) * 0.1))
        parts.append(f"the top 10% of rows ({k}) make up {s.nlargest(k).sum() / s.sum():.0%} "
                     f"of total {metric}")
    one_sign = (s > 0).all() or (s < 0).all()
    if one_sign and med != 0 and abs(mean - med) / abs(med) > 0.25:
        side = "above" if mean > med else "below"
        parts.append(f"the average ({fmt(mean)}) is well {side} the typical row ({fmt(med)}), "
                     f"so a few extreme values pull it")
    else:
        parts.append(f"a typical row is {fmt(med)}, from {fmt(s.min())} to {fmt(s.max())}")
    q1, q3 = s.quantile([0.25, 0.75])
    iqr = q3 - q1
    n_out = int(((s < q1 - 1.5 * iqr) | (s > q3 + 1.5 * iqr)).sum())
    if iqr > 0 and n_out:
        parts.append(f"{n_out} outlier row(s)")
    if (s < 0).any():
        parts.append(f"{int((s < 0).sum())} negative row(s)")
    blank = data[metric].isna().mean()
    if blank:
        parts.append(f"{blank:.0%} blank")
    return f"**{metric} · Overview:** " + "; ".join(parts) + "."


def driver_insight(data, metric, cols):
    others = [c for c in cols if c != metric]
    if not others:
        return None
    sub = data[[metric] + others].dropna()
    if len(sub) < 10 or sub[metric].nunique() < 2:
        return None
    others = [c for c in others if sub[c].nunique() > 1]
    if not others:
        return None
    corr = sub[others].corrwith(sub[metric]).dropna()
    if corr.empty:
        return None
    bits = []
    if corr.max() >= 0.3:
        bits.append(f"{corr.idxmax()} rises with it ({corr.max():+.2f})")
    if corr.min() <= -0.3:
        bits.append(f"{corr.idxmin()} tends to be higher when it is lower ({corr.min():+.2f})")
    if not bits:
        return (f"**{metric} · Drivers:** no other number column has a clear straight-line "
                f"link with it (all correlations below 0.3).")
    return f"**{metric} · Drivers:** " + "; ".join(bits) + ". This shows association, not cause."


def quality_insight(data, cols, skip):
    notes = []
    for col in cols:
        if col == skip:
            continue
        s = data[col].dropna()
        bits = []
        if len(s) >= 5 and s.nunique() > 1:
            q1, q3 = s.quantile([0.25, 0.75])
            iqr = q3 - q1
            n_out = int(((s < q1 - 1.5 * iqr) | (s > q3 + 1.5 * iqr)).sum())
            if iqr > 0 and n_out:
                bits.append(f"{n_out} outlier(s)")
        if data[col].isna().mean() > 0:
            bits.append(f"{data[col].isna().mean():.0%} blank")
        if (s < 0).any():
            bits.append(f"{int((s < 0).sum())} negative")
        if bits:
            notes.append(f"{col} ({', '.join(bits)})")
    if not notes:
        return None
    return "**Other number columns · Check before trusting:** " + "; ".join(notes) + "."


# ---------- Load data ----------
file = st.file_uploader("Upload a dataset", type=["csv", "tsv", "txt", "xlsx"])
if st.button("Try sample data"):
    st.session_state["sample"] = True
if file:
    st.session_state["sample"] = False
if not file and not st.session_state.get("sample"):
    st.stop()

source = file if file else "sample_data.xlsx"
name = file.name if file else "sample_data.xlsx"

try:
    if name.lower().endswith(".xlsx"):
        sheets = pd.read_excel(source, sheet_name=None)
        names = list(sheets)
        biggest = max(names, key=lambda n: len(sheets[n]))
        sheet = st.selectbox("Sheet", names, index=names.index(biggest))
        raw = sheets[sheet]
    else:
        raw = read_csv_any(source)
except Exception as e:
    st.error(f"Could not read this file: {e}")
    st.stop()

if raw.empty:
    st.warning("This file has no rows.")
    st.stop()
raw = prepare(raw)

# ---------- Clean ----------
df, log = clean(raw)

st.subheader("Cleaning report")
st.write(f"Rows: {len(raw)} before, {len(df)} after")
for item in log:
    st.write("•", item)
st.dataframe(safe(df.head()))
st.write("Missing values")
st.dataframe(df.isna().sum().rename("missing"))

# ---------- Column roles ----------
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

# ---------- Filters and chart choices ----------
with st.sidebar:
    with st.expander("Filters"):
        for col in by_role["category"]:
            picked = st.multiselect(str(col), df[col].dropna().unique(), key=f"filter_{col}")
            if picked:
                df = df[df[col].isin(picked)]
    chart_cols = st.multiselect("Category columns to chart", by_role["category"],
                                default=by_role["category"][:6])

if df.empty:
    st.warning("No data matches these filters.")
    st.stop()

# ---------- Dashboard ----------
st.subheader("Dashboard")
st.metric("Total rows", f"{len(df):,}")
kpis.append(("Total rows", f"{len(df):,}"))
if not by_role["number"]:
    st.info("No number columns found, so only counts are shown.")

metric = how = None
if by_role["number"]:
    default = next((i for w in LIKELY_MEASURES for i, c in enumerate(by_role["number"])
                    if w in words(c)), 0)
    metric = st.selectbox("Measure", by_role["number"], index=default)
    mw = words(metric)
    use_sum = bool(mw & ADDITIVE_WORDS) and not (mw & AVERAGE_WORDS)
    how = st.radio("Calculation", ["sum", "mean"], index=0 if use_sum else 1,
                   horizontal=True, key=f"how_{metric}")

    a_, b_, c_ = st.columns(3)
    a_.metric(f"{how.title()} of {metric}", f"{df[metric].agg(how):,.2f}")
    b_.metric("Highest", f"{df[metric].max():,.2f}")
    c_.metric("Lowest", f"{df[metric].min():,.2f}")
    kpis += [(f"{how.title()} of {metric}", f"{df[metric].agg(how):,.2f}"),
             ("Highest", f"{df[metric].max():,.2f}"),
             ("Lowest", f"{df[metric].min():,.2f}")]
    st.caption(f"Formula: {how}({metric}) over the filtered rows. Blank values are skipped. "
               f"Not sure sum or mean fits? Switch above: totals suit amounts and counts, "
               f"averages suit rates, ages and ratings.")

    with st.expander("Outlier check (IQR method)"):
        rows = []
        for col in by_role["number"]:
            q1, q3 = df[col].quantile([0.25, 0.75])
            iqr = q3 - q1
            low, high = q1 - 1.5 * iqr, q3 + 1.5 * iqr
            rows.append({
                "column": col,
                "outliers": int(((df[col] < low) | (df[col] > high)).sum()),
                "lower limit": round(low, 2),
                "upper limit": round(high, 2),
            })
        st.dataframe(pd.DataFrame(rows))

        q1, q3 = df[metric].quantile([0.25, 0.75])
        iqr = q3 - q1
        flagged = df[(df[metric] < q1 - 1.5 * iqr) | (df[metric] > q3 + 1.5 * iqr)]
        st.write(f"Largest flagged rows for {metric} ({len(flagged)} in total):")
        st.dataframe(safe(flagged.sort_values(metric, ascending=False).head(10)))
        st.caption("A value is flagged if it lies more than 1.5 × IQR beyond Q1 or Q3. "
                   "Flagged rows are kept in the totals, so check them before deciding what to do.")

    if df[metric].notna().any():
        show(px.histogram(df, x=metric, title=f"Distribution of {metric}"))

    if len(by_role["number"]) >= 3:
        with st.expander("Correlation between number columns"):
            corr = df[by_role["number"]].corr()
            show(px.imshow(corr, text_auto=".2f", zmin=-1, zmax=1,
                           color_continuous_scale="RdBu", title="Correlation"))

    if by_role["date"]:
        date = st.selectbox("Date column", by_role["date"])
        freq, unit, adj = time_unit(df[date])
        trend = make_trend(df, date, metric, how, freq)
        if len(trend):
            trend.index = trend.index.astype(str)
            show(px.line(x=trend.index, y=trend.values, markers=True,
                         labels={"x": unit.title(), "y": metric},
                         title=f"{adj.title()} trend of {metric}"))
            st.caption(f"Grouped by {unit} because the data covers "
                       f"{(df[date].max() - df[date].min()).days:,} days. "
                       f"The first or last {unit} may be incomplete.")
            for note in date_insights(df, date, metric, how, freq, unit, adj):
                st.write(note)
                insights.append(note)

for col in chart_cols:
    if metric:
        data = df.groupby(col)[metric].agg(how)
    else:
        data = df[col].value_counts()
    data = data.sort_values(ascending=False).head(10)
    if data.empty:
        continue
    label = metric or "Rows"
    show(px.bar(x=data.index.astype(str), y=data.values,
                labels={"x": col, "y": label}, title=f"{label} by {col}"))
    note = category_insight(df, col, metric, how, by_role["number"])
    if note:
        st.write(note)
        insights.append(note)

# ---------- Measure insights ----------
st.subheader(f"Insights for {metric}" if metric else "Insights")
extra = []
if metric:
    extra += [t for t in (measure_insight(df, metric, how),
                          driver_insight(df, metric, by_role["number"]),
                          quality_insight(df, by_role["number"], metric)) if t]
for note in extra:
    st.write(note)
insights += extra
if not insights:
    st.info("Not enough data to write insights for this file.")


# ---------- Downloads ----------
def build_report():
    esc = html.escape
    parts = [
        "<html><head><meta charset='utf-8'><title>Dashboard report</title>"
        "<style>body{font-family:Arial,sans-serif;max-width:1000px;margin:30px auto;padding:0 16px}"
        ".kpis{display:flex;gap:12px;flex-wrap:wrap}"
        ".kpi{background:#f3f4f6;border-radius:8px;padding:12px 18px}"
        ".kpi b{display:block;font-size:22px}</style></head><body>",
        f"<h1>Dashboard report</h1><p>Source: {esc(name)} &middot; {len(df):,} rows after cleaning</p>",
        "<div class='kpis'>" + "".join(
            f"<div class='kpi'>{esc(k)}<b>{esc(v)}</b></div>" for k, v in kpis) + "</div>",
    ]
    for i, fig in enumerate(figs):
        parts.append(fig.to_html(full_html=False, include_plotlyjs="cdn" if i == 0 else False))
    parts.append("<h2>Insights</h2><ul>" + "".join(
        f"<li>{esc(t.replace('**', ''))}</li>" for t in insights) + "</ul></body></html>")
    return "".join(parts)


left, right = st.columns(2)
left.download_button("Download dashboard (HTML)", build_report(), "dashboard.html", "text/html")
right.download_button("Download cleaned data (CSV)", df.to_csv(index=False), "cleaned.csv")