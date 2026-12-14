"""hopforge command line: build a chain, or validate a config."""

from __future__ import annotations

import argparse
import sys

import yaml

from . import __version__
from .core import ChainSpec, apply_full, apply_verge_merge, validate


def _load_yaml(path: str):
    with open(path, encoding="utf-8") as fh:
        return yaml.safe_load(fh)


def _load_exits(path: str) -> list[dict]:
    data = _load_yaml(path)
    if isinstance(data, dict) and "proxies" in data:
        return data["proxies"]
    if isinstance(data, dict):
        return [data]
    if isinstance(data, list):
        return data
    raise ValueError("exit file must be a proxy mapping, a list, or {proxies: [...]}")


def _dump(data) -> str:
    return yaml.safe_dump(data, allow_unicode=True, sort_keys=False)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="hopforge",
        description="Wire a persistent transit -> exit chain into a Mihomo config.",
    )
    parser.add_argument("--version", action="version", version=f"hopforge {__version__}")
    sub = parser.add_subparsers(dest="command", required=True)

    build = sub.add_parser("build", help="build a chained config or merge snippet")
    build.add_argument("config", help="base Mihomo YAML (e.g. exported subscription)")
    build.add_argument("--exit", required=True, help="YAML file with your exit node(s)")
    build.add_argument("--transit-filter", help="regex selecting transit nodes by name")
    build.add_argument("--transit", action="append", default=[], help="transit node name (repeatable)")
    build.add_argument(
        "--route-domain",
        action="append",
        default=[],
        help="domain suffix to route via the exit group (repeatable)",
    )
    build.add_argument(
        "--format",
        choices=["full", "verge-merge"],
        default="full",
        help="full merged config, or a merge snippet that survives subscription updates",
    )
    build.add_argument("-o", "--output", help="write here instead of stdout")

    check = sub.add_parser("validate", help="check a config for broken chain references")
    check.add_argument("config", help="Mihomo YAML to check")

    args = parser.parse_args(argv)

    try:
        config = _load_yaml(args.config)
        if not isinstance(config, dict):
            raise ValueError("config must be a YAML mapping")

        if args.command == "validate":
            issues = validate(config)
            for issue in issues:
                print(issue)
            if not issues:
                print("OK: no chain problems found")
            return 1 if any(i.level == "error" for i in issues) else 0

        spec = ChainSpec(
            exit_proxies=_load_exits(args.exit),
            transit_filter=args.transit_filter,
            transit_names=args.transit,
            route_domains=args.route_domain,
        )
        result = apply_full(config, spec) if args.format == "full" else apply_verge_merge(config, spec)

        if args.format == "full":
            issues = validate(result)
            for issue in issues:
                print(issue, file=sys.stderr)
            if any(i.level == "error" for i in issues):
                return 1

        text = _dump(result)
        if args.output:
            with open(args.output, "w", encoding="utf-8") as fh:
                fh.write(text)
            print(f"wrote {args.output}", file=sys.stderr)
        else:
            sys.stdout.write(text)
        return 0
    except (OSError, ValueError, yaml.YAMLError) as exc:
        print(f"hopforge: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
