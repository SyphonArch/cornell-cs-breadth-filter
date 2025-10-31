#!/usr/bin/env python3
# Usage:
#   python run.py [--url ROSTER_URL]
# Behavior:
#   - Always loads the matrix from Cornell's Academic Planning page.
#   - If --url is provided, filters the matrix by offered courses from that roster URL.
#   - Always prints pretty JSON (families condensed like 611X\{6114, 6120}).
#   - Also prints a human-readable table with clear banners separating sections.
#   - Family specs like 58xx\{5820, 5830,5850} are supported (exclusion semantics).

import sys, re, requests, argparse, json
from bs4 import BeautifulSoup

DEFAULT_MATRIX_URL = "https://www.cs.cornell.edu/phd-computer-science/academic-planning"


def _norm_code(s: str) -> str:
    s = (s or "").strip().upper()
    s = re.sub(r"\s+", " ", s)
    s = re.sub(r"\bCS\s+", "", s)
    s = re.sub(r"\(CT\)", "", s, flags=re.IGNORECASE).strip()
    return s

def _family_regex(fam: str):
    body = re.escape(fam.upper()).replace("X", r"\d")
    return re.compile(rf"^{body}$")

def _resolve_entries(entries, offered_set):
    out = set()
    for e in entries:
        if isinstance(e, str):
            if e in offered_set:
                out.add(e)
        else:
            fam = e["family"]
            ex = set(e.get("exclude", []))
            rx = _family_regex(fam)
            for c in offered_set:
                if c in ex:
                    continue
                if rx.match(c):
                    out.add(c)
    return sorted(out)

def filter_matrix(offered_courses, matrix):
    offered_set = set(_norm_code(c) for c in offered_courses)
    filtered = {}
    for area, cols in matrix.items():
        filtered[area] = {}
        for style, entries in cols.items():
            filtered[area][style] = _resolve_entries(entries, offered_set)
    return filtered

def print_matrix(filtered):
    # Preserve the original column order (insertion order from parsing)
    col_names = []
    for area_cols in filtered.values():
        for cn in area_cols.keys():
            if cn not in col_names:
                col_names.append(cn)
    w_area = 40
    w_col  = 30
    header = f"{'Research Area':<{w_area}} | " + " | ".join(f"{cn:<{w_col}}" for cn in col_names)
    sep = "-" * len(header)
    print(header); print(sep)
    for area, cols in filtered.items():
        row_vals = {cn: ", ".join(cols.get(cn, [])) for cn in col_names}
        line = f"{area:<{w_area}} | " + " | ".join(f"{row_vals[cn]:<{w_col}}" for cn in col_names)
        print(line)

def print_matrix_pretty(matrix):
    # Preserve original header order parsed from HTML
    col_names = list(next(iter(matrix.values())).keys()) if matrix else []
    w_area = 40
    w_col  = 30
    header = f"{'Research Area':<{w_area}} | " + " | ".join(f"{cn:<{w_col}}" for cn in col_names)
    sep = "-" * len(header)
    print(header); print(sep)
    for area, cols in matrix.items():
        row_vals = {cn: ", ".join(_entry_str(e) for e in cols.get(cn, [])) for cn in col_names}
        line = f"{area:<{w_area}} | " + " | ".join(f"{row_vals[cn]:<{w_col}}" for cn in col_names)
        print(line)

def matrix_to_pretty_json_obj(matrix):
    """Convert matrix entries to strings (e.g., 611X{6114, 6120}) for readable JSON."""
    out = {}
    for area, cols in matrix.items():
        out_cols = {}
        for col_name, entries in cols.items():
            out_cols[col_name] = [_entry_str(e) for e in entries]
        out[area] = out_cols
    return out

def _prune_empty(obj):
    """Recursively prune empty dicts/lists. Leave strings and non-containers as-is."""
    if isinstance(obj, dict):
        pruned = {}
        for k, v in obj.items():
            pv = _prune_empty(v)
            # Drop empty dicts/lists
            if pv == {} or pv == []:
                continue
            pruned[k] = pv
        return pruned
    if isinstance(obj, list):
        # Remove falsy items (e.g., empty strings) and keep others
        return [x for x in obj if x]
    return obj

def _entry_str(e):
    if isinstance(e, str):
        return e
    fam = e["family"]
    ex = e.get("exclude", [])
    if ex:
        return f"{fam}\\{{{', '.join(ex)}}}"
    return fam

def fetch_offered_codes(url: str):
    r = requests.get(url, headers={"User-Agent": "matrix-filter/1.0"}, timeout=15)
    r.raise_for_status()
    soup = BeautifulSoup(r.text, "lxml")
    codes = set()
    for div in soup.select("div.title-subjectcode"):
        text = div.get_text(" ", strip=True)
        m = re.search(r"\bCS\s*(\d{4})\b", text, re.IGNORECASE)
        if m:
            codes.add(m.group(1))
    return sorted(codes)

def _parse_cell_to_entries(cell_html: str):
    if not cell_html:
        return []
    txt = BeautifulSoup(cell_html, "lxml").get_text(" ", strip=True)
    txt = txt.replace("\u00a0", " ")
    txt = re.sub(r"\s+", " ", txt).strip()

    entries = []
    fam_pat = re.compile(r"(\d{2,4}x+)\\\{\s*([^}]*)\s*\}", re.IGNORECASE)

    def _consume_excludes(m):
        fam = _norm_code(m.group(1))
        ex = [t.strip() for t in m.group(2).split(",") if re.fullmatch(r"\d{4}", t.strip())]
        entries.append({"family": fam, "exclude": ex})
        return " "

    txt_wo_fam = fam_pat.sub(_consume_excludes, txt)

    for tok in txt_wo_fam.split(","):
        tok = _norm_code(tok)
        if not tok:
            continue
        if re.fullmatch(r"\d{2,4}x+", tok, re.IGNORECASE):
            entries.append({"family": tok, "exclude": []})
        elif re.fullmatch(r"\d{4}", tok):
            entries.append(tok)
    return entries

def _parse_matrix_table_html(html: str):
    html = html if "<table" in html.lower() else f"<table>{html}</table>"
    soup = BeautifulSoup(html, "lxml")
    rows = soup.select("tr")
    if not rows:
        raise ValueError("No <tr> rows found in matrix tbody HTML.")

    # Find header row: look for the row that contains the style headers
    # e.g., Theoretical | Systems | Applied (ignore "Research Styles" row)
    style_names = {"theoretical", "systems", "applied"}
    col_indices = {}
    for tr in rows:
        # Prefer explicit <th>, but our input uses <td>
        texts = [el.get_text(" ", strip=True) for el in tr.find_all(["th", "td"])]
        lowered = [t.lower() for t in texts]
        # Map only recognized style headers to their indices
        tmp = {texts[i]: i for i, t in enumerate(lowered) if t in style_names}
        if len(tmp) >= 2:  # usually 3; proceed if we found at least two
            col_indices = tmp
            break

    if not col_indices:
        raise ValueError("Could not determine style header columns (Theoretical/Systems/Applied).")
    matrix = {}
    for tr in rows:
        tds = tr.find_all("td")
        if not tds:
            continue
        texts = [td.get_text(" ", strip=True) for td in tds]
        if len(texts) <= 2:
            continue
        area = texts[1] if len(texts) > 1 else ""
        if not area or area.lower() in {"research styles", "research areas"}:
            continue
        matrix.setdefault(area, {})
        for name, idx in col_indices.items():
            if idx >= len(tds):
                continue
            cell_html = str(tds[idx])
            entries = _parse_cell_to_entries(cell_html)
            matrix[area].setdefault(name, []).extend(entries)
    return matrix

def load_matrix_from_url(matrix_url: str):
    resp = requests.get(matrix_url, headers={"User-Agent": "matrix-filter/1.0"}, timeout=5)
    resp.raise_for_status()
    soup = BeautifulSoup(resp.text, "lxml")

    # Find candidate tables containing the expected headers
    candidates = soup.find_all("table")
    if not candidates:
        raise ValueError("No <table> elements found on page.")

    target_table = None
    want_headers = {"theoretical", "systems", "applied"}
    for tbl in candidates:
        text = tbl.get_text(" ", strip=True).lower()
        if "research styles" in text and sum(1 for w in want_headers if w in text) >= 2:
            target_table = tbl
            break
    # Fallback: table that has most of desired headers even if 'research styles' not present
    if target_table is None:
        best_score, best_tbl = -1, None
        for tbl in candidates:
            text = tbl.get_text(" ", strip=True).lower()
            score = sum(1 for w in want_headers if w in text)
            if score > best_score:
                best_score, best_tbl = score, tbl
        if best_score >= 2:
            target_table = best_tbl

    if target_table is None:
        raise ValueError("Could not locate the matrix table with expected headers on the page.")

    return _parse_matrix_table_html(str(target_table))

def main():
    parser = argparse.ArgumentParser(description="Load Cornell CS matrix and optionally filter by roster URL.")
    parser.add_argument("--url", type=str, help="URL of course roster; if omitted, prints full matrix JSON")
    args = parser.parse_args()

    print("Loading matrix from Cornell...")

    # Load the matrix from Cornell
    try:
        matrix = load_matrix_from_url(DEFAULT_MATRIX_URL)
    except (requests.RequestException, ValueError) as e:
        print(f"Failed to load matrix from URL '{DEFAULT_MATRIX_URL}': {e}")
        sys.exit(3)

    # If roster URL is provided, print full matrix JSON and filtered JSON; else print full matrix JSON only
    if args.url:
        print(f"Fetching offered course codes from roster URL: {args.url} ...")
        offered = fetch_offered_codes(args.url)
        if not offered:
            print("No course codes found at URL.")
            sys.exit(2)

        print("Fltering matrix by offered courses...")
        filtered = filter_matrix(offered, matrix)
        print("\n===== MATRIX =====\n")
        print(json.dumps(matrix_to_pretty_json_obj(matrix), indent=2, ensure_ascii=False))
        pruned = _prune_empty(filtered)
        if pruned:
            print("\n===== FILTERED RESULTS =====\n")
            print(json.dumps(matrix_to_pretty_json_obj(pruned), indent=2, ensure_ascii=False))
    else:
        print("\n===== MATRIX =====\n")
        print(json.dumps(matrix_to_pretty_json_obj(matrix), indent=2, ensure_ascii=False))

if __name__ == "__main__":
    main()

