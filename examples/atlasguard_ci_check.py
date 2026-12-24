"""Run AtlasGuard contract analysis for a pull-request CI job."""

import argparse
import json
import sys
from pathlib import Path

import httpx


def read_document(path: str) -> dict[str, object]:
    return json.loads(Path(path).read_text(encoding="utf-8"))


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Fail CI when an AtlasGuard schema change is breaking.",
    )
    parser.add_argument("--base", required=True, help="Base branch schema JSON file")
    parser.add_argument("--head", required=True, help="Pull request schema JSON file")
    parser.add_argument("--name", required=True, help="Contract name")
    parser.add_argument(
        "--schema-type",
        choices=("json-schema", "openapi"),
        default="json-schema",
    )
    parser.add_argument(
        "--url",
        default="https://atlasguard.onrender.com",
        help="AtlasGuard service base URL",
    )
    parser.add_argument(
        "--api-key",
        default=None,
        help="AtlasGuard API key; local development may omit it",
    )
    parser.add_argument(
        "--fail-on-review",
        action="store_true",
        help="Fail review-classified changes as well as breaking changes",
    )
    args = parser.parse_args()

    headers = {"X-API-Key": args.api_key} if args.api_key else {}
    payload = {
        "name": args.name,
        "schema_type": args.schema_type,
        "before": read_document(args.base),
        "after": read_document(args.head),
        "fail_on_review": args.fail_on_review,
    }
    response = httpx.post(
        f"{args.url.rstrip('/')}/api/v1/schemas/ci/check",
        headers=headers,
        json=payload,
        timeout=30,
    )
    response.raise_for_status()
    result = response.json()
    diff = result["diff"]
    print(
        f"AtlasGuard: {diff['compatibility']} "
        f"({diff['severity']}) - {len(diff['changes'])} field change(s)"
    )
    for change in diff["changes"]:
        print(
            f"- {change['path']}: {change['change']} "
            f"[{change['compatibility']}, {change['severity']}]"
        )
    if not result["passed"]:
        print("Contract check failed.", file=sys.stderr)
    return int(result["exit_code"])


if __name__ == "__main__":
    raise SystemExit(main())
