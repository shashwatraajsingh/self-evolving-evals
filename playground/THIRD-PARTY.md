# Third-party runtime

The generated runtime contains unmodified Pyodide 0.27.7 (Mozilla Public License 2.0) and its CPython 3.12 standard library and SQLite module, downloaded and checksum-verified by `scripts/prepare_runtime.py`.

- Pyodide source: https://github.com/pyodide/pyodide/tree/0.27.7
- Pyodide license: [PYODIDE-LICENSE.txt](PYODIDE-LICENSE.txt)
- CPython license: https://docs.python.org/3.12/license.html
- SQLite: https://www.sqlite.org/copyright.html

The playground does not use Pyodide to execute user-provided code. It only invokes the fixed repository adapter with bounded JSON inputs.
