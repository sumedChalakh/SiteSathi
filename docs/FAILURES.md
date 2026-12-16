# Failure Log

Add a row the moment something breaks, including our own mistakes.

| ID | Stage | What broke | How found | Root cause | Fix | Status |
| --- | --- | --- | --- | --- | --- | --- |
| F1 | 0 | `pytest -q` failed with `ModuleNotFoundError: No module named 'app'` | Running `pytest -q` | `pytest` executable did not include repository root on `sys.path` | Added `pytest.ini` with `pythonpath = .` | Fixed |
