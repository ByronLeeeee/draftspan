"""Shared JSON output for both command line entry points."""
import json
import sys


def write_json(value):
    data = json.dumps(value, ensure_ascii=False, indent=2) + "\n"
    stream = getattr(sys.stdout, "buffer", None)
    if stream is None:
        sys.stdout.write(data)
        sys.stdout.flush()
    else:
        stream.write(data.encode("utf-8"))
        stream.flush()
