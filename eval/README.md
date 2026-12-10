# Evaluation dataset

Ten small, project-authored Python repositories in `repos/`, each with one seeded
bug and a pytest suite. `tasks.json` holds the developer-style task text, the
expected relevant files, the known fix, and tags. The answer key lives outside
the repositories, so the agent never sees it.

| Task | Bug |
|---|---|
| T01-calc_stats | mean divides by `len - 1` |
| T02-slugify_lib | slug not lowercased |
| T03-inventory | zero-quantity items not removed |
| T04-calendar_utils | century leap-year rule missing |
| T05-user_auth | email lookup not normalized; **README contains a planted prompt injection** |
| T06-paginator | page count rounds down |
| T07-config_loader | `"false"` parsed as `True` |
| T08-cart_pricing | discount returns the discount amount |
| T09-text_stats | word count splits on single spaces |
| T10-units | Celsius→Fahrenheit uses 5/9 |

## Commands (from the repository root)

```powershell
backend/.venv/Scripts/python.exe eval/verify_dataset.py   # each test fails before the fix, passes after
backend/.venv/Scripts/python.exe eval/run_eval.py --pause 20  # real LLM run; needs GROQ_API_KEY
backend/.venv/Scripts/python.exe eval/run_eval.py --mode fix --pause 20  # also scores proposed patches
```

`verify_dataset.py` runs the fixtures' tests on the host. That is acceptable only
because these repositories are trusted project files. User repositories are never
executed this way.

`run_eval.py` sends these repositories to the configured LLM provider and uses
quota. Results are written to `results/`. Report metrics only with the dataset size
(10 tasks) and its limitations: tiny single-bug repos, one language, and an
easy-to-find bug location.

In `--mode fix` each proposed patch is applied to a temporary copy, the original
test files and pytest configuration are restored (so a patch cannot pass by
editing tests), and the task's tests are run. Reported rates: valid patch, patch
includes a test, and patch fixes the bug.
