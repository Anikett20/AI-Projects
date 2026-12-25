import argparse
import json
import sys

from .bench import benchmark, gate
from .common import Problem, strict_json


def main():
    parser = argparse.ArgumentParser(prog="python -m relay")
    commands = parser.add_subparsers(dest="command", required=True)
    serve = commands.add_parser("serve")
    serve.add_argument("--port", type=int, default=8771)
    commands.add_parser("benchmark")
    check = commands.add_parser("gate")
    for name, default in (("base", "lexical"), ("candidate", "guarded")):
        check.add_argument("--" + name, choices=["lexical", "guarded"], default=default)
    check.add_argument("--thresholds", type=argparse.FileType("r", encoding="utf8"))
    args = parser.parse_args()
    try:
        if args.command == "serve":
            from .server import serve

            serve(args.port)
        elif args.command == "benchmark":
            report = benchmark()
            for r in report["runs"]:
                print(r["id"], json.dumps(r["summary"]))
        else:
            result = gate(
                args.base,
                args.candidate,
                strict_json(args.thresholds.read()) if args.thresholds else {},
            )
            print(json.dumps(result, indent=2))
            return 0 if result["passed"] else 1
    except Problem as e:
        print(json.dumps({"error": str(e), "passed": False}))
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
