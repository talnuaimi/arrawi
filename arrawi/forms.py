"""Checks a form (a JSON schema) against the rules of the model's service for structured answers, before it is sent.

Every model step goes through model.call(), which runs form_problems() first, so a form the service would refuse is
caught here, in the tests and on every computer, instead of as an error from the service.

The rules, from the service's documentation on structured outputs:
- an object lists its properties and sets "additionalProperties": false
- "enum" values are text, numbers, true/false or null, and each must fit the field's declared type
- a field that takes two types ("type": ["string", "null"]) counts as a union; at most 16 in a request.
  Arrawi's forms use none: "nothing here" is an empty text
- at most 24 optional fields (fields not listed under "required") in a request
- not supported: minimum, maximum, multipleOf, minLength, maxLength, oneOf, not, minItems other than 0 or 1, maxItems,
  uniqueItems, recursion, "anyOf" beside "type" or "properties"
Arrawi adds two rules of its own: every field is required, and an enum never holds the same value twice.
"""
UNSUPPORTED = ("minimum", "maximum", "exclusiveMinimum", "exclusiveMaximum", "multipleOf", "minLength", "maxLength",
               "oneOf", "not", "maxItems", "uniqueItems", "patternProperties", "if", "then", "else")
TYPES = {"string": str, "integer": int, "number": (int, float), "boolean": bool, "null": type(None)}
MOST_UNIONS = 16
MOST_OPTIONAL = 24


def _fits(value, kind):
    if kind in ("integer", "number") and isinstance(value, bool):
        return False
    return isinstance(value, TYPES.get(kind, object))


def form_problems(form):
    """Plain sentences, one per problem; an empty list when the service will accept the form."""
    problems, counts = [], {"unions": 0, "optional": 0}

    def walk(node, where):
        if not isinstance(node, dict):
            problems.append(f"{where} is not a schema")
            return
        for word in UNSUPPORTED:
            if word in node:
                problems.append(f"{where} uses {word}, which the service does not take")
        if "anyOf" in node and ("type" in node or "properties" in node):
            problems.append(f"{where} has anyOf beside type or properties")
        if node.get("minItems", 0) not in (0, 1):
            problems.append(f"{where} has minItems {node['minItems']}; only 0 or 1 are taken")
        kinds = node.get("type")
        if isinstance(kinds, list):
            counts["unions"] += 1
            if "enum" in node:
                problems.append(f"{where} has a list of values under two types {kinds}; the service refuses this")
        if "anyOf" in node:
            counts["unions"] += 1
            for number, part in enumerate(node["anyOf"]):
                walk(part, f"{where}.anyOf[{number}]")
        if "enum" in node:
            values = node["enum"]
            if not isinstance(values, list) or not values:
                problems.append(f"{where} has an empty list of values")
            else:
                declared = kinds if isinstance(kinds, list) else ([kinds] if kinds else list(TYPES))
                for value in values:
                    if isinstance(value, (dict, list)):
                        problems.append(f"{where} has a value that is not plain: {value!r}")
                    elif not any(_fits(value, kind) for kind in declared):
                        problems.append(f"{where} has the value {value!r}, which is not of type {kinds}")
                if len(set(map(repr, values))) != len(values):
                    problems.append(f"{where} lists a value twice")
        if kinds == "object" or "properties" in node:
            properties = node.get("properties", {})
            if node.get("additionalProperties") is not False:
                problems.append(f"{where} must set additionalProperties to false")
            required = node.get("required", [])
            missing = [name for name in properties if name not in required]
            unknown = [name for name in required if name not in properties]
            counts["optional"] += len(missing)
            if missing:
                problems.append(f"{where} leaves {', '.join(missing)} optional; Arrawi's forms ask for every field")
            if unknown:
                problems.append(f"{where} requires {', '.join(unknown)}, which it does not list")
            for name, part in properties.items():
                walk(part, f"{where}.{name}")
        if kinds == "array" or "items" in node:
            if "items" not in node:
                problems.append(f"{where} is a list without items")
            else:
                walk(node["items"], f"{where}[]")

    walk(form, "form")
    if counts["unions"] > MOST_UNIONS:
        problems.append(f"the form has {counts['unions']} fields of two types; the service takes at most {MOST_UNIONS}")
    if counts["optional"] > MOST_OPTIONAL:
        problems.append(f"the form has {counts['optional']} optional fields; the service takes at most {MOST_OPTIONAL}")
    return problems
