# cornell-cs-breadth-filter

Filters a dated local cache of the Cornell CS PhD breadth matrix against a Cornell Classes roster URL. `--update-matrix` refreshes the cache, while `--url` filters it. Normal filtering runs never open Confluence.

- Primary usage: provide a roster `--url` to get the breadth options that are actually offered this term. The full cached matrix is printed first for context.
- `--update-matrix` and `--url ROSTER_URL` are mutually exclusive. With neither, the script prints its help and exits.

> This targets the Cornell CS Field PhD Breadth Matrix on Confluence.

## Requirements

- Python 3.8+
- Dependencies in `requirements.txt`:
  - `lxml`
  - `bs4`
  - `requests`
  - `selenium`

## Setup & run

Install dependencies and run the script. Examples:

```bash
pip install -r requirements.txt

# Open Chrome, complete Cornell login, and replace the dated local cache:
python run.py --update-matrix

# Filter against a Cornell roster (primary):
python run.py --url "https://classes.cornell.edu/search/roster/SP26?q=&subjects%5B%5D=CS&days-type=any&location%5B%5D=NYCTECH&distrReqs-type=any&explStudies-type=any&pi="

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

`python run.py --update-matrix` opens the Confluence page in a Selenium-controlled Chrome window. After you complete Cornell login and confirm that the matrix is visible, pressing Enter parses the table and atomically replaces `matrix-cache.json`. The cache records both the source URL and an ISO 8601 UTC `updated_at` timestamp. A failed login or parse leaves the prior cache unchanged.

Normal runs never contact Confluence: they read the dated local cache, detect the columns (Theoretical, Systems, Applied), fetch offered CS codes from `--url`, and filter the matrix. If no valid cache exists, the script tells you to run `python run.py --update-matrix`. A cache older than 90 days is still used, but produces a warning on stderr with its timestamp and the refresh command.
