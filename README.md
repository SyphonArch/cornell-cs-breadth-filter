# cornell-cs-breadth-filter

Filters the Cornell CS PhD breadth matrix against the Cornell Classes roster. If you omit `--url`, it prints the full matrix as a quick sanity check of the parser.

- Primary usage: provide a roster `--url` to get the breadth options that are actually offered this term (results are printed). The full matrix is also printed first for context.
- Sanity check: run without `--url` to print only the full matrix.

> This targets the Cornell CS PhD breadth matrix on the Academic Planning page.

## Requirements

- Python 3.8+
- Dependencies in `requirements.txt`:
  - `lxml`
  - `bs4`
  - `requests`

## Setup & run

Install dependencies and run the script. Examples:

```bash
pip install -r requirements.txt

# Filter against a Cornell roster (primary):
python run.py --url "https://classes.cornell.edu/search/roster/SP26?q=&subjects%5B%5D=CS&days-type=any&location%5B%5D=NYCTECH&distrReqs-type=any&explStudies-type=any&pi="

# Sanity-check the parser (no filtering):
python run.py
```

### Recommended roster URL filtering

To get accurate filtered results, build the roster URL so it already restricts to relevant subjects/locations/term (for example, CS courses at a specific campus or semester).

Pass that URL directly to `--url` so the script receives only the relevant roster page.

### Example output structure (truncated)

```
===== MATRIX =====
{
  "Algorithms/ Theory": {
    "Theoretical": [
      "58XX{5820, 5830, 5850}",
      "68XX{6828}"
    ],
    "Systems": [],
    "Applied": []
  },
  "AI": { ... }
}

===== FILTERED RESULTS =====
{
  "AI": {
    "Systems": ["5775"],
    "Applied": ["5382", "5788"]
  }
}
```

## How it works

Fetches the matrix table from Cornell's Academic Planning page, detects the columns (Theoretical, Systems, Applied), and parses cells into course codes or family patterns (e.g., `58XX{...}`). When `--url` is provided the script fetches offered CS codes from the roster and filters the matrix, pruning empty sections.