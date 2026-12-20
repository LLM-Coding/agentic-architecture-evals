# AGENTS.md

Instructions for every agent that works in this repository, whatever the harness.

- This file is the only instruction file. Do not add harness-specific files such as `CLAUDE.md`.
- Write everything in English.
- Documentation is AsciiDoc under `src/docs/`. Start with `src/docs/PRD.adoc`.
- Use the terms of the PRD's "Ubiquitous language" section. Do not invent synonyms.
- Code lives in `src/aaevals/`, tests in `tests/`. Write the test first. Run `python -m pytest` before you commit.
- To conduct an evaluation, follow `src/docs/protocol.adoc` to the letter.
- Scripts write the files under `results/` and `verdicts/`. Never edit one by hand.
- `runs/` holds the local files of runs, the subject's files among them. Never commit one.
- Evaluations are data under `evaluations/`; `evaluations/README.adoc` explains the format. Run `python -m aaevals validate` after you change one.
