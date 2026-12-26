import re
from pathlib import Path

import pandas as pd
import pdfplumber

PDF_PATH = Path("data/raw/men_big_air_milano_2026.pdf")
OUT_PATH = Path("data/processed/men_big_air_milano_2026.csv")

# Start of every run line, e.g.
# "1 6 2533813 FROSTAD Tormod NOR 2002 Run 1 r-NB-d-Bio-14-sf 95 95 ..."
# On runs 2 and 3 the name is missing, so that part is optional.
RUN_LINE = re.compile(
    r"^(?P<rank>\d+) (?P<bib>\d+) (?P<fis_code>\d+) "
    r"(?:(?P<name>.+?) )?"
    r"(?P<noc>[A-Z]{3}) (?P<yob>\d{4}) "
    r"Run (?P<run>\d) (?P<rest>.+)$"
)


def parse_tail(tokens):
    """Total and FIS points, which are sometimes glued together."""
    joined = "".join(tokens)
    m = re.fullmatch(r"(\d+\.\d{2})(\d+\.\d{2})", joined)
    if m:
        return float(m.group(1)), float(m.group(2))
    return None, None


def parse_rest(rest):
    """Everything after 'Run N': trick, judge scores, score + jump ID, totals."""
    tokens = rest.split()
    out = {"trick": None, "ji": None, "score": None, "status": "OK",
           "total": None, "fis_points": None}
    for i in range(1, 7):
        out[f"j{i}"] = None

    if tokens[0] == "DNS":
        out["status"] = "DNS"
        return out

    m = re.fullmatch(r"DNI([ABC])", tokens[0])
    if m:  # did not improve, no trick code listed
        out["status"], out["ji"] = "DNI", m.group(1)
        out["total"], out["fis_points"] = parse_tail(tokens[1:])
        return out

    out["trick"] = tokens[0]

    m = re.fullmatch(r"DNI([ABC])", tokens[1])
    if m:  # did not improve, trick code listed
        out["status"], out["ji"] = "DNI", m.group(1)
        out["total"], out["fis_points"] = parse_tail(tokens[2:])
        return out

    for i, tok in enumerate(tokens[1:7], start=1):
        out[f"j{i}"] = int(tok)
    m = re.fullmatch(r"(\d+\.\d{2})([ABC])", tokens[7])
    out["score"], out["ji"] = float(m.group(1)), m.group(2)
    out["total"], out["fis_points"] = parse_tail(tokens[8:])
    return out


def parse_text(text):
    rows, names, phase = [], {}, None
    for line in text.splitlines():
        line = line.strip()
        if line.startswith("Results from Final"):
            phase = "Final"
        elif line.startswith("Results from Qualification"):
            phase = "Qualification"
        m = RUN_LINE.match(line)
        if not m:
            continue
        d = m.groupdict()
        if d["name"]:
            names[d["fis_code"]] = d["name"]
        row = {
            "phase": phase,
            "rank": int(d["rank"]),
            "bib": int(d["bib"]),
            "fis_code": d["fis_code"],
            "noc": d["noc"],
            "yob": int(d["yob"]),
            "run": int(d["run"]),
        }
        row.update(parse_rest(d["rest"]))
        rows.append(row)

    df = pd.DataFrame(rows)
    df["name"] = df["fis_code"].map(names)
    return df


def mark_counted(df):
    """Best score per jump ID for each athlete, then the top two of those."""
    df["counted"] = False
    ok = df[df["status"] == "OK"]
    best = ok.loc[ok.groupby(["fis_code", "ji"])["score"].idxmax()]
    top2 = best.sort_values("score", ascending=False).groupby("fis_code").head(2)
    df.loc[top2.index, "counted"] = True
    return df


def check_judges(df):
    """Run score should equal the mean of the middle four judge scores."""
    def ok(row):
        if row["status"] != "OK":
            return None
        j = sorted(row[f"j{i}"] for i in range(1, 7))
        return abs(sum(j[1:-1]) / 4 - row["score"]) < 0.01
    df["judge_check"] = df.apply(ok, axis=1)
    return df


def main():
    with pdfplumber.open(PDF_PATH) as pdf:
        text = "\n".join(page.extract_text() or "" for page in pdf.pages)

    df = parse_text(text)
    df = mark_counted(df)
    df = check_judges(df)

    # Sanity checks
    print(f"{len(df)} rows, {df['fis_code'].nunique()} athletes, "
          f"{(df['status'] == 'OK').sum()} scored runs")
    print("Judge check failures:", (df["judge_check"] == False).sum())

    computed = df[df["counted"]].groupby("fis_code")["score"].sum()
    reported = df.dropna(subset=["total"]).set_index("fis_code")["total"]
    bad = computed[(computed - reported).abs() > 0.01]
    print("Total mismatches:", len(bad))

    OUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    df.to_csv(OUT_PATH, index=False)
    print(df.head(9).to_string())


if __name__ == "__main__":
    main()