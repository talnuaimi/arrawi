# Working on Arrawi

This page is for anyone changing Arrawi's code. It says where things live, how to add the usual things, and the rules a
change must keep. The user's guide is [README.md](README.md).

## Set up and check

```
pip install -e ".[test]"
pytest tests                 # every test; no key, no network; about two minutes
python tools/smoke.py        # a short run of an installed Arrawi, from any folder away from the source
```

Every push runs the tests on GitHub (`.github/workflows/tests.yml`): on Python 3.10 to 3.13, on the lowest library
versions Arrawi allows (`tools/lowest-versions.txt`), and on the built package, installed alone. A release runs that same
workflow first (every job of it), then tests what it built, and publishes only if all of it passed. The branch that releases are made from is `main`; work for the next version is
done on a branch and joined to `main` when it is ready.

## Where things live

| Part | Files |
| --- | --- |
| Loading a table, what each column holds | `arrawi/table.py`, `arrawi/kinds.py` |
| One ask, step by step (query, words, checks) | `arrawi/card.py`, `arrawi/steps.py`, `arrawi/prompts.py`, `arrawi/forms.py` |
| Running a query safely | `arrawi/guard.py` |
| Following a result column back through the query | `arrawi/lineage.py` |
| The number check and the currency check | `arrawi/checks.py` |
| The dotted lines under traced numbers | `arrawi/number_sources.py` |
| The one place a model is called, and the settings | `arrawi/model.py` |
| Charts | `arrawi/charts/` (one file per family of charts in `views/`) |
| Pages | `arrawi/dashboard.py`, `arrawi/narrative.py`, `arrawi/narrative_words.py` |
| Every word list | `arrawi/words.yaml` (read by `arrawi/words.py`) |
| Writing any file | `arrawi/files.py` |

## The rules a change must keep

1. **Nothing written for one case.** A fix is a general rule. It never names a dataset, a column, a question or a
   sentence seen in a test.
2. **Lists live in `words.yaml`.** Words that mark a year, a share, a currency, a month and so on are in that one
   file, where a user can read and change them. `tests/test_words_file.py` fails when a list creeps into the code.
3. **Every fix has a test that fails without it.** Write the test as the rule ("the same number gets the same check
   however the query is spelled") and try the rule on several cases.
4. **The model never gets the table.** It is sent names, documentation, a summary and a result of at most 60 rows.
   With `stats=False` or `documentation=False` nothing those switches withhold may reach it, on a second try either.
5. **Checks do not guess.** When the code cannot tell what a number is, it says nothing about it; it does not pick
   the likelier reading.
6. **Files are written through `files.write`**, all or nothing.
7. **Messages are one plain sentence** (`ArrawiProblem`), saying what to do next.

## How to add

**A chart.** Follow "Adding a chart type" in the README. `test_every_chart_name_is_wired_up` fails if a step is missing.

**A model provider.** In `arrawi/model.py`, write one function like `_anthropic(system, message, schema, max_tokens)`
that returns `(reply, usage)`, and add it to `PROVIDERS` at the bottom of the file. Read the settings with `_now()`,
never from `SETTINGS` directly, so a table's or an ask's own model is respected. Nothing else changes.

**A word or a list of words.** Add it to `arrawi/words.yaml` under the list it belongs to. A new list is read in
`arrawi/words.py` and used by name.

**A kind of column** (like year or country). Add its words to `data_types` and the name lists in `words.yaml`, and
its rule to `arrawi/kinds.py`. Every later step reads the one record in `table.kinds`; do not guess the kind again
elsewhere.

**A rule for what a percentage becomes.** In `arrawi/lineage.py`, `_amount` says what each operation of a query does to
a column written with a % sign. Add the operation there, with a test in the style of `tests/test_third_review.py`.
An operation that is not listed leaves the column unresolved, which is the safe answer.

**A check.** Return a `Check(code, sentence, items)` (`arrawi/checks.py`). Code elsewhere finds a check by its code,
never by its wording, so the sentence can be improved freely.

**A test for a fault someone found.** First write the test that shows it, then the fix. Tests use a stand-in for
the model (a function that returns a filled-in form), so they need no key.

## Saved files

`card.save("card.json")` and `chart.save("chart.json")` write files people keep. The rule:

- **A newer Arrawi opens every file an older one saved.** When a part is added to the file, a file without that part
  must still open, with the part's usual value. A test removes each part in turn and loads the file.
- **An empty part is a missing part.** A part that is not what it should be is refused with the part named.
- **The form number** (`arrawi_card`, `arrawi_chart`) goes up only when an older Arrawi could misread a newer file.
  An Arrawi that meets a higher number than it knows asks to be updated instead of guessing.
- **What a saved result means is saved with it** (what each of its numbers is: a count, an amount, a percentage, a
  change in percentage points, kept in `card.told["numbers"]` and worked out in one place, `arrawi/quantity.py`; which
  currencies the data names; and what the table said about the result: `card.told`), and holds until a new query replaces the result. No step that
  runs after the result is made reads the table again; it reads the card. A test gives a loaded card a table that
  refuses every read.

## Libraries

The lowest versions Arrawi allows are in `pyproject.toml`, and the same versions are pinned in
`tools/lowest-versions.txt` and tested on every push. Raise a lowest version only when the tests need it, and change
both files together. The chart renderer (`vl-convert-python`) is pinned to one version on purpose: a new renderer can
move every picture by a pixel, so it is changed deliberately, with the gallery looked over. The `anthropic` library
has no lowest version tested, because the tests call no model; use a current one.

## Versions and releases

The version is in `pyproject.toml` and `arrawi/__init__.py`. A number ending in `.dev0` is a working copy that is not
released. Each change a user would notice gets a line in [CHANGELOG.md](CHANGELOG.md). A release is made by
publishing a GitHub release from `main`; `.github/workflows/release.yml` runs every job of the tests workflow, tests the built package and publishes it.
