# Contributing

Thank you for your interest in improving this project! Contributions are welcome and appreciated.

## Ways to Contribute

- **Bug reports** — Open an issue describing what happened, what you expected, and the full error output
- **Filter improvements** — PropertyGuru sometimes updates their URL parameters; PRs that fix or extend filter support are very welcome
- **New features** — New export formats, new filter types, additional property portals
- **Documentation** — Fixes, better examples, translations

## Development Setup

```bash
git clone https://github.com/kleash/propertyguru-scraper.git
cd propertyguru-scraper

python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
playwright install chromium
```

## Running Tests

```bash
# Offline tests only (no network required, fast)
pytest tests/test_pipeline.py::test_excel_column_headers \
       tests/test_pipeline.py::test_excel_deduplication_on_merge \
       tests/test_pipeline.py::test_excel_summary_sheet -v

# Full integration suite (requires network, ~7 minutes)
pytest tests/ -v
```

The live integration tests fetch real pages from PropertyGuru and will be slow.
The three offline tests run in under a second and should always pass.

## Submitting a Pull Request

1. Fork the repo and create a branch: `git checkout -b my-fix`
2. Make your changes
3. Run the offline tests: `pytest tests/test_pipeline.py -k "excel"`
4. Commit with a clear message describing what changed and why
5. Open a PR — describe the problem you are solving and how you tested it

## Coding Conventions

- Keep `parsers.py` pure (no I/O, no network calls)
- All search parameters belong in `config.py`; never hardcode URLs in logic files
- Match the existing code style (no external formatter enforced, just be consistent)
- Do not commit `.jsonl`, `.xlsx`, `crawl_data_*/`, or `debug_screenshots/` directories

## Reporting Cloudflare Issues

Cloudflare configurations change. If the scraper starts failing consistently after an update, please open an issue with:

- The error message and full log output
- The page number where it started failing
- The contents of the relevant `debug_screenshots/blocked_page_*.html` file (first 200 lines is enough)
