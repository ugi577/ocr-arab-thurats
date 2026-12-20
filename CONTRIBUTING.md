# Contributing to ocr-arab-thurats

Thank you for helping. This tool serves people who edit, translate, and publish classical Arabic books, so careful readers of Arabic are as valuable here as programmers.

## Ways to help

- **Report a misreading.** Open an issue with the page image (public-domain only), what the tool produced, and what the page says. Point at the exact word or line.
- **Share test pages.** Pages from public-domain printed books or manuscripts (with their source and edition) help us measure accuracy. Jawi, Pegon, poetry, tables, and commentary layouts (matn / sharḥ / ḥāshiya) are especially useful.
- **Improve the docs.** The full manual is in Indonesian ([README.id.md](README.id.md)); English translations of its sections are welcome.
- **Write code.** See the issues labelled `good first issue`.

## Ground rules

1. **Never "correct" text automatically.** Checkers (`arab.periksa`, `arab.banding`, `ayat.verifikasi`) only report. Fixes go back to the page image or to a human.
2. **Only `model.py` touches the network.** The core (`skema`, `arab`, `ayat`, `citra`, `kitab`, `word`, `epub`) stays deterministic and offline.
3. **Keep backward compatibility.** Existing JSON v1 readers and the public functions must not break. If you change `kitab.ATURAN_ARAB` or the JSON schema, explain why in the pull request.
4. **No personal data and no copyrighted scans.** Test images must be public domain or your own, with their source written in `tests/data/SUMBER.md`. API keys never go in the repo.

## Development setup

```bash
git clone https://github.com/ugi577/ocr-arab-thurats.git && cd ocr-arab-thurats
python3 -m venv .venv
.venv/bin/pip install -e .
.venv/bin/python -m unittest discover -s tests
```

The tests must pass and must never call the network (use the fake clients in `tests/`). CI runs them on Python 3.11 and 3.13.

## Pull requests

- Keep each pull request to one change, with a test when you change behaviour.
- Commit messages and code comments may be in English or Indonesian.
- Describe what you changed and how you checked it. For OCR changes, say which pages you measured (`ocr-arab ukur`) and the CER before and after.

## Conduct

Be kind and assume good faith. Disagreements about readings are settled by the page image and by the printed edition, not by who argues longest.
