# agentic-architecture-evals

Agentic practice runs on belief, not evidence.
This project turns claims such as "AsciiDoc beats Markdown for agents" into automated evaluations and runs them across harnesses and models.

Status: early draft. Start with the [Product Requirements Document](src/docs/PRD.adoc).

Results so far: the verdict reports in [verdicts/](verdicts/), each derived by a script from the series records in [results/](results/).

## Develop

You need Python 3.11 or newer and Asciidoctor (`gem install asciidoctor`).

```bash
pip install -e '.[dev]'
python -m pytest            # run the tests
python -m aaevals validate  # prove that every evaluation is ready to run
python -m aaevals verdict S-001  # derive the verdict report again from the series records
```

To add an evaluation, read [evaluations/README.adoc](evaluations/README.adoc).
