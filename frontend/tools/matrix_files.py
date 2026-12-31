"""Write the matrix files that `miasma.light_matrix` reads, the same way from each tool, or check a committed one."""

import datetime
import json
import sys


def write_or_check(path, matrix, check):
    """Write `matrix` to `path`, or with `check` compare it with what is there and exit with status 1 if it differs.

    A file whose other fields have not changed keeps the date it was made on, so running a tool again makes no diff.
    """
    committed = json.loads(path.read_text()) if path.exists() else None
    if committed is not None:
        matrix["provenance"]["made_on"] = committed["provenance"]["made_on"]
        if matrix == committed:
            print(f"{path}: up to date")
            return
    if check:
        sys.exit(f"{path}: differs from what this tool makes")
    matrix["provenance"]["made_on"] = datetime.date.today().isoformat()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(matrix, indent=2, sort_keys=True) + "\n")
    print(f"{path}: written")
