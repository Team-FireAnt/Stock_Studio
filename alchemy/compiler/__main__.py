import argparse
from pathlib import Path
import sys

from .codegen import compile_source


def main():
    parser = argparse.ArgumentParser(description="Alchemy compiler")
    parser.add_argument("command", choices=["check", "compile", "disasm"])
    parser.add_argument("source", type=Path)
    parser.add_argument("-o", "--output", type=Path)
    args = parser.parse_args()
    if args.command == "compile" and args.output is None:
        parser.error("compile에는 --output이 필요합니다.")
    try:
        module = compile_source(args.source.read_text(encoding="utf-8-sig"))
        if args.command == "compile":
            args.output.write_text(module, encoding="utf-8")
        elif args.command == "disasm":
            print(module, end="")
        else:
            print("OK")
    except (ValueError, OSError, RecursionError) as error:
        print(error, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
