#!/usr/bin/env python3
# Usage:
#   python run.py --url ROSTER_URL
#   python run.py --update-matrix
# Behavior:
#   - Uses a dated local cache of the Cornell CS Field Confluence matrix.
#   - The --update-matrix flag opens Chrome for interactive Cornell login.
#   - If --url is provided, filters the matrix by offered courses from that roster URL.
#   - Always prints pretty JSON (families condensed like 611X\{6114, 6120}).
#   - Also prints a human-readable table with clear banners separating sections.
#   - Family specs like 58xx\{5820, 5830,5850} are supported (exclusion semantics).

import sys, re, requests, argparse, json
from datetime import datetime, timedelta, timezone
from pathlib import Path
from bs4 import BeautifulSoup

DEFAULT_MATRIX_URL = "https://confluence.cornell.edu/spaces/csfield/pages/642351533/CS+Field+PhD+Breadth+Matrix"
MATRIX_CACHE_PATH = Path(__file__).with_name("matrix-cache.json")
MATRIX_CACHE_MAX_AGE = timedelta(days=90)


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

    for m in re.finditer(r"(?<!\d)(\d{2,4}x+|\d{4})(?!\d)", txt_wo_fam, re.IGNORECASE):
        tok = _norm_code(m.group(1))
        if "X" in tok:
            entries.append({"family": tok, "exclude": []})
        else:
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
    area_index = None
    for tr in rows:
        # Prefer explicit <th>, but our input uses <td>
        texts = [el.get_text(" ", strip=True) for el in tr.find_all(["th", "td"])]
        lowered = [t.lower() for t in texts]
        # Map only recognized style headers to their indices
        tmp = {texts[i]: i for i, t in enumerate(lowered) if t in style_names}
        if len(tmp) >= 2:  # usually 3; proceed if we found at least two
            col_indices = tmp
            for prior_tr in rows[:rows.index(tr)]:
                prior_texts = [el.get_text(" ", strip=True) for el in prior_tr.find_all(["th", "td"])]
                for i, text in enumerate(prior_texts):
                    if text.lower() == "research areas":
                        area_index = i
                        break
            break

    if not col_indices:
        raise ValueError("Could not determine style header columns (Theoretical/Systems/Applied).")
    if area_index is None:
        raise ValueError("Could not determine the Research Areas column.")
    matrix = {}
    for tr in rows:
        tds = tr.find_all("td")
        if not tds:
            continue
        texts = [td.get_text(" ", strip=True) for td in tds]
        if area_index >= len(texts):
            continue
        area = texts[area_index]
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

def _parse_matrix_page(html: str):
    soup = BeautifulSoup(html, "lxml")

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

def update_matrix_cache():
    try:
        from selenium import webdriver
    except ImportError as e:
        raise RuntimeError("Selenium is not installed; run: pip install -r requirements.txt") from e

    driver = webdriver.Chrome()
    try:
        driver.get(DEFAULT_MATRIX_URL)
        input(
            "Complete Cornell login in the Chrome window and wait for the breadth "
            "matrix to appear, then press Enter here..."
        )
        matrix = _parse_matrix_page(driver.page_source)
    finally:
        driver.quit()

    if not matrix:
        raise ValueError("The authenticated page did not contain any matrix rows.")

    cached_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
    cache = {
        "source_url": DEFAULT_MATRIX_URL,
        "updated_at": cached_at,
        "matrix": matrix,
    }
    temporary_path = MATRIX_CACHE_PATH.with_suffix(".json.tmp")
    temporary_path.write_text(json.dumps(cache, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    temporary_path.replace(MATRIX_CACHE_PATH)
    return cached_at, matrix

def load_matrix_cache():
    if not MATRIX_CACHE_PATH.exists():
        raise ValueError(f"Matrix cache does not exist; run: python run.py --update-matrix")
    try:
        cache = json.loads(MATRIX_CACHE_PATH.read_text(encoding="utf-8"))
        source_url = cache["source_url"]
        updated_at = cache["updated_at"]
        matrix = cache["matrix"]
    except (json.JSONDecodeError, KeyError, TypeError) as e:
        raise ValueError(f"Invalid matrix cache: {MATRIX_CACHE_PATH}") from e
    if source_url != DEFAULT_MATRIX_URL or not isinstance(updated_at, str) or not isinstance(matrix, dict):
        raise ValueError(f"Invalid matrix cache metadata: {MATRIX_CACHE_PATH}")
    try:
        updated_at_datetime = datetime.fromisoformat(updated_at)
    except ValueError as e:
        raise ValueError(f"Invalid matrix cache timestamp: {updated_at}") from e
    if updated_at_datetime.tzinfo is None:
        raise ValueError(f"Matrix cache timestamp has no timezone: {updated_at}")
    now = datetime.now(timezone.utc)
    if updated_at_datetime > now:
        raise ValueError(f"Matrix cache timestamp is in the future: {updated_at}")
    if now - updated_at_datetime > MATRIX_CACHE_MAX_AGE:
        print(
            f"WARNING: Matrix cache is older than 90 days (updated at {updated_at}); "
            "run: python run.py --update-matrix",
            file=sys.stderr,
        )
    return updated_at, matrix

def main():
    parser = argparse.ArgumentParser(
        description=(
            "Read the dated local Cornell CS breadth-matrix cache and filter it by the required "
            "roster URL. Use --update-matrix to create or refresh the cache."
        )
    )
    action = parser.add_mutually_exclusive_group()
    action.add_argument("--update-matrix", action="store_true", help="refresh the local matrix cache")
    action.add_argument("--url", type=str, help="URL of the Cornell course roster to filter against")
    args = parser.parse_args()

    if not args.update_matrix and not args.url:
        parser.print_help()
        return

    if args.update_matrix:
        try:
            cached_at, matrix = update_matrix_cache()
        except (RuntimeError, ValueError) as e:
            print(f"Failed to update matrix cache: {e}")
            sys.exit(3)
        print(f"Updated {MATRIX_CACHE_PATH} at {cached_at} with {len(matrix)} research areas.")
        return

    try:
        cached_at, matrix = load_matrix_cache()
    except ValueError as e:
        print(f"Failed to load matrix cache: {e}")
        sys.exit(3)
    print(f"Using matrix cache updated at {cached_at}.")

    print(f"Fetching offered course codes from roster URL: {args.url} ...")
    offered = fetch_offered_codes(args.url)
    if not offered:
        print("No course codes found at URL.")
        sys.exit(2)

    print("Filtering matrix by offered courses...")
    filtered = filter_matrix(offered, matrix)
    print("\n===== MATRIX =====\n")
    print(json.dumps(matrix_to_pretty_json_obj(matrix), indent=2, ensure_ascii=False))
    pruned = _prune_empty(filtered)
    if pruned:
        print("\n===== FILTERED RESULTS =====\n")
        print(json.dumps(matrix_to_pretty_json_obj(pruned), indent=2, ensure_ascii=False))

if __name__ == "__main__":
    main()
