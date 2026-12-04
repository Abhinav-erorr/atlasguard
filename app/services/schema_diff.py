"""Deterministic field-level schema comparison."""

import json
from typing import Any

from app.schemas.registry import (
    ChangeKind,
    Compatibility,
    SchemaChange,
    SchemaDiffRead,
    SchemaType,
    Severity,
)

_DOCUMENTATION_FIELDS = {
    "$comment",
    "description",
    "example",
    "examples",
    "externalDocs",
    "summary",
    "title",
}
_SET_FIELDS = {"enum", "required"}
_METHODS = {"delete", "get", "head", "options", "patch", "post", "put", "trace"}
_SEVERITY_ORDER = {"info": 0, "low": 1, "medium": 2, "high": 3}


def _escape_pointer(value: str) -> str:
    """Escape a path token according to JSON Pointer."""

    return value.replace("~", "~0").replace("/", "~1")


def _child_path(path: str, token: str) -> str:
    """Append one JSON Pointer token."""

    return f"{path}/{_escape_pointer(token)}"


def _canonical(value: Any) -> str:
    """Serialize a JSON value consistently for set-like comparisons."""

    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def _documentation_change(path: str) -> bool:
    field = path.rsplit("/", 1)[-1].replace("~1", "/").replace("~0", "~")
    return field in _DOCUMENTATION_FIELDS and "properties" not in _pointer_parts(path)


def _pointer_parts(path: str) -> list[str]:
    return [part.replace("~1", "/").replace("~0", "~") for part in path.split("/") if part]


def _classify(
    path: str,
    kind: ChangeKind,
    before: Any,
    after: Any,
) -> tuple[Compatibility, Severity]:
    """Assess compatibility and severity using conservative schema rules."""

    parts = _pointer_parts(path)
    field = parts[-1] if parts else ""
    parent = parts[-2] if len(parts) > 1 else ""
    if _documentation_change(path):
        return "non-breaking", "info"

    if kind == "added" and parent == "required":
        return "breaking", "high"
    if kind == "removed" and parent == "required":
        return "non-breaking", "low"
    if field == "required" and parent != "required":
        was_required = before is True
        is_required = after is True
        return ("breaking", "high") if is_required and not was_required else ("non-breaking", "low")
    if parent == "enum":
        return ("non-breaking", "low") if kind == "added" else ("breaking", "high")

    if kind == "added":
        if field == "const":
            return "breaking", "high"
        if field == "format":
            return "review", "medium"
        if field == "enum":
            return "review", "medium"
        if field == "required" and after is True:
            return "breaking", "high"
        if field in {"minimum", "exclusiveMinimum", "minLength", "minItems", "minProperties"}:
            return "breaking", "high"
        if field in {"additionalProperties", "nullable"} and after is False:
            return "breaking", "high"
        if field in {"maximum", "exclusiveMaximum", "maxLength", "maxItems", "maxProperties"}:
            return "breaking", "high"
        if parent == "properties":
            return "non-breaking", "low"
        if parent == "paths" or (
            len(parts) >= 3 and parts[-3] == "paths" and field.lower() in _METHODS
        ):
            return "non-breaking", "low"
        return "non-breaking", "low"

    if kind == "removed":
        if field in {"minimum", "exclusiveMinimum", "minLength", "minItems", "minProperties"}:
            return "non-breaking", "low"
        if field in {"maximum", "exclusiveMaximum", "maxLength", "maxItems", "maxProperties"}:
            return "non-breaking", "low"
        if field in {"format", "const"}:
            return "non-breaking", "low"
        if field == "additionalProperties" and before is False:
            return "non-breaking", "low"
        if field == "enum":
            return "review", "medium"
        return "breaking", "high"

    if field in {"type", "const"}:
        return "breaking", "high"
    if field in {"minimum", "exclusiveMinimum", "minLength", "minItems", "minProperties"}:
        if isinstance(before, (int, float)) and isinstance(after, (int, float)):
            return ("breaking", "high") if after > before else ("non-breaking", "low")
    if field in {"maximum", "exclusiveMaximum", "maxLength", "maxItems", "maxProperties"}:
        if isinstance(before, (int, float)) and isinstance(after, (int, float)):
            return ("breaking", "high") if after < before else ("non-breaking", "low")
    if field == "additionalProperties" and isinstance(before, bool) and isinstance(after, bool):
        return ("breaking", "high") if before and not after else ("non-breaking", "low")
    if field == "nullable" and isinstance(before, bool) and isinstance(after, bool):
        return ("breaking", "high") if before and not after else ("non-breaking", "low")
    if field == "deprecated":
        return "non-breaking", "info"
    return "review", "medium"


def _append_change(
    changes: list[SchemaChange],
    path: str,
    kind: ChangeKind,
    before: Any = None,
    after: Any = None,
) -> None:
    compatibility, severity = _classify(path, kind, before, after)
    changes.append(
        SchemaChange(
            path=path or "/",
            change=kind,
            compatibility=compatibility,
            severity=severity,
            before=before,
            after=after,
        )
    )


def _compare(
    before: Any,
    after: Any,
    path: str,
    changes: list[SchemaChange],
) -> None:
    if isinstance(before, dict) and isinstance(after, dict):
        for key in sorted(before.keys() | after.keys()):
            child_path = _child_path(path, key)
            if key not in before:
                if key in _SET_FIELDS and isinstance(after[key], list):
                    _compare([], after[key], child_path, changes)
                else:
                    _append_change(changes, child_path, "added", after=after[key])
            elif key not in after:
                if key in _SET_FIELDS and isinstance(before[key], list):
                    _compare(before[key], [], child_path, changes)
                else:
                    _append_change(changes, child_path, "removed", before=before[key])
            else:
                _compare(before[key], after[key], child_path, changes)
        return

    if isinstance(before, list) and isinstance(after, list):
        field = path.rsplit("/", 1)[-1].replace("~1", "/").replace("~0", "~")
        if field in _SET_FIELDS:
            before_items = {_canonical(item): (index, item) for index, item in enumerate(before)}
            after_items = {_canonical(item): (index, item) for index, item in enumerate(after)}
            for item_key in sorted(before_items.keys() - after_items.keys()):
                index, item = before_items[item_key]
                _append_change(changes, _child_path(path, str(index)), "removed", before=item)
            for item_key in sorted(after_items.keys() - before_items.keys()):
                index, item = after_items[item_key]
                _append_change(changes, _child_path(path, str(index)), "added", after=item)
            return
        if before != after:
            _append_change(changes, path, "modified", before=before, after=after)
        return

    if before != after or type(before) is not type(after):
        _append_change(changes, path, "modified", before=before, after=after)


def diff_schema_documents(
    *,
    name: str,
    schema_type: SchemaType,
    from_version: int,
    to_version: int,
    before: dict[str, Any],
    after: dict[str, Any],
) -> SchemaDiffRead:
    """Compare two documents and return ordered field changes with assessments."""

    changes: list[SchemaChange] = []
    _compare(before, after, "", changes)
    compatibility: Compatibility
    if any(change.compatibility == "breaking" for change in changes):
        compatibility = "breaking"
    elif any(change.compatibility == "review" for change in changes):
        compatibility = "review"
    else:
        compatibility = "non-breaking"
    severity: Severity = "info"
    for change in changes:
        if _SEVERITY_ORDER[change.severity] > _SEVERITY_ORDER[severity]:
            severity = change.severity
    return SchemaDiffRead(
        name=name,
        schema_type=schema_type,
        from_version=from_version,
        to_version=to_version,
        compatibility=compatibility,
        severity=severity,
        changes=changes,
    )
