"""Validate bio.tools JSON files against the development schema."""

import argparse
import json
import sys
from pathlib import Path

from jsonschema import Draft202012Validator
from jsonschema.exceptions import SchemaError


SCHEMA_PATH = Path(__file__).with_name("biotoolsj.json")


def read_json(path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as error:
        raise ValueError(f"line {error.lineno}, column {error.colno}: {error.msg}") from error


def make_validators(schema):
    Draft202012Validator.check_schema(schema)
    batch = Draft202012Validator(schema)
    return batch, batch.evolve(schema={"$ref": "#/$defs/tool"})


def without_api_nulls(value, node, definitions):
    """Treat null in optional tool metadata as an unset API field."""
    if reference := node.get("$ref"):
        definition = definitions[reference.removeprefix("#/$defs/")]
        node = {**definition, **node}
    if node.get("readOnly"):
        return value
    if isinstance(value, list) and "items" in node:
        return [without_api_nulls(item, node["items"], definitions) for item in value]
    if not isinstance(value, dict):
        return value

    fields = node.get("properties", {})
    required = node.get("required", [])
    output = dict(value)
    for key in value.keys() & fields.keys():
        field = fields[key]
        if (
            value[key] is None
            and key not in required
            and not field.get("readOnly")
            and "null" not in field.get("type", ())
        ):
            del output[key]
        else:
            output[key] = without_api_nulls(value[key], field, definitions)
    return output


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("files", nargs="*", type=Path, help="JSON files with a tool or an array of tools")
    parser.add_argument("--check-schema", action="store_true", help="check the schema without requiring record files")
    parser.add_argument("--api", action="store_true", help="treat null optional metadata in bio.tools API records as unset")
    args = parser.parse_args()
    if not args.files and not args.check_schema:
        parser.error("provide at least one JSON file or use --check-schema")

    try:
        schema = read_json(SCHEMA_PATH)
        batch, tool = make_validators(schema)
    except SchemaError as error:
        print(f"{SCHEMA_PATH}: {error.json_path}: {error.message}", file=sys.stderr)
        return 1
    except (OSError, ValueError) as error:
        print(f"{SCHEMA_PATH}: {error}", file=sys.stderr)
        return 1

    invalid = False
    for path in args.files:
        try:
            data = read_json(path)
        except (OSError, ValueError) as error:
            print(f"{path}: {error}", file=sys.stderr)
            invalid = True
            continue

        if not isinstance(data, (dict, list)):
            print(f"{path}: $: expected a tool object or an array of tools", file=sys.stderr)
            invalid = True
            continue

        single = isinstance(data, dict)
        validator = tool if single else batch
        if args.api:
            definitions = schema["$defs"]
            data = without_api_nulls(data, definitions["tool"] if single else schema, definitions)
        for error in validator.iter_errors(data):
            print(f"{path}: {error.json_path}: {error.message}", file=sys.stderr)
            invalid = True

    return int(invalid)


if __name__ == "__main__":
    sys.exit(main())
