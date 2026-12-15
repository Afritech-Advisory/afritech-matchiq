"""Read an Afritech tag file (v1.0 or v1.1, docs/DATA_FORMAT.md).

    python tools/afritech_reader.py match_tags.csv

Thin entry point over afritech_matchdata.tags.read_tags: blank jerseys, extra time and new event
types load; bad files stop with a clear message; possession and ball state stay empty.
"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from afritech_matchdata.tags import TagFormatError, read_tags  # noqa: E402


def main(path):
    try:
        tags = read_tags(path)
    except TagFormatError as e:
        sys.exit(f"{path}: {e}")
    v = {t.format_version for t in tags}
    print(f"{len(tags)} tags, format {', '.join(sorted(v))}, periods {sorted({t.period for t in tags})}")


if __name__ == "__main__":
    main(sys.argv[1])
