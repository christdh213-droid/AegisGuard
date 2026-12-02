"""Mint a generic requester capability; payee restriction requires explicit --payee."""
import argparse
from pathlib import Path
from aegisgate.capabilities import mint

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tools", required=True, nargs="+", help="Allowed tool names (space or comma separated)")
    parser.add_argument("--requester", required=True)
    parser.add_argument("--cap-minor", type=int, default=100000)
    parser.add_argument("--ttl", type=int, default=300)
    parser.add_argument("--root-key-file", type=Path, required=True, help="Root private key hex file")
    parser.add_argument("--payee", help="Explicit user-consented recipient restriction")
    args = parser.parse_args()
    tools = [tool for group in args.tools for tool in group.split(",") if tool]
    print(mint(args.root_key_file.read_text().strip(), args.requester, tools, args.cap_minor, args.ttl, args.payee))

if __name__ == "__main__":
    main()
