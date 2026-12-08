"""Load sample contracts and print their diff, lineage, impact, and explanation."""

import json
import os
from pathlib import Path
from uuid import uuid4

import httpx

BASE_URL = os.environ.get("ATLASGUARD_DEMO_URL", "http://127.0.0.1:8000")
API_KEY = os.environ.get("ATLASGUARD_API_KEY")
EXAMPLES = Path(__file__).parent


def load_document(filename: str) -> dict[str, object]:
    return json.loads((EXAMPLES / filename).read_text(encoding="utf-8"))


def main() -> None:
    suffix = uuid4().hex[:8]
    customers = f"customers-{suffix}"
    invoices = f"invoices-{suffix}"
    headers = {"X-API-Key": API_KEY} if API_KEY else {}
    with httpx.Client(base_url=BASE_URL, timeout=15, headers=headers) as client:
        for filename in ("customer-v1.json", "customer-v2.json"):
            response = client.post(
                "/api/v1/schemas",
                json={
                    "name": customers,
                    "schema_type": "json-schema",
                    "document": load_document(filename),
                    "description": "AtlasGuard sample customer contract.",
                },
            )
            response.raise_for_status()

        response = client.post(
            "/api/v1/schemas",
            json={
                "name": invoices,
                "schema_type": "json-schema",
                "document": load_document("invoice.json"),
                "description": "Invoice service consumes customer identifiers.",
            },
        )
        response.raise_for_status()

        response = client.post(
            "/api/v1/lineage",
            json={
                "upstream_name": customers,
                "downstream_name": invoices,
                "upstream_field": "/properties/id",
                "downstream_field": "/properties/customer_id",
                "relationship": "consumes",
                "description": "Invoice customer_id is sourced from Customer id.",
            },
        )
        response.raise_for_status()

        results = {
            "diff": client.get(
                f"/api/v1/schemas/{customers}/diff",
                params={"from_version": 1, "to_version": 2},
            ),
            "lineage": client.get(f"/api/v1/lineage/{customers}"),
            "impact": client.get(
                f"/api/v1/schemas/{customers}/impact",
                params={"from_version": 1, "to_version": 2},
            ),
            "explanation": client.post(
                f"/api/v1/schemas/{customers}/explain",
                json={"from_version": 1, "to_version": 2},
            ),
        }
        for response in results.values():
            response.raise_for_status()
        for name, response in results.items():
            print(f"\n{name.upper()}")
            print(json.dumps(response.json(), indent=2))


if __name__ == "__main__":
    main()
