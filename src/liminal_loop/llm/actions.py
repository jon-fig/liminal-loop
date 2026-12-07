"""Validate a single untrusted JSON proposal before it reaches the engine."""
import json
import re

from jsonschema import Draft202012Validator

from ..simulation.puzzle import LETTERS, SLOTS
from ..simulation.controller import DecisionError


def object_schema(**fields):
    return dict(type="object", properties=fields, required=list(fields), additionalProperties=False)


def action_schema(verb, **fields):
    return object_schema(action={"const": verb}, **fields)


OBJECT_ID = {"type": "string", "minLength": 1, "maxLength": 80}
ACTION_SCHEMA = {"oneOf": [
    action_schema("move", target=OBJECT_ID),
    action_schema("investigate", target=OBJECT_ID),
    action_schema("investigate", target=OBJECT_ID,
                  input=object_schema(slot={"type": "integer", "minimum": 0, "maximum": SLOTS-1},
                                      letter={"enum": list(LETTERS)})),
    action_schema("investigate", target=OBJECT_ID,
                  input=object_schema(word={"type": "string", "minLength": 1, "maxLength": 80})),
    action_schema("speak", target=OBJECT_ID, text={"type": "string", "pattern": r"\S", "maxLength": 400}),
]}
_VALIDATOR = Draft202012Validator(ACTION_SCHEMA)


def valid_action(action):
    """Shared structural validation for provider proposals and engine submissions."""
    if not _VALIDATOR.is_valid(action):
        return False
    return all(not any((ord(c) < 32 and c not in "\n\t") or 0xd800 <= ord(c) <= 0xdfff for c in value)
               for value in (action.get("text", ""), action.get("target", "")))


def provider_schema(node):
    """Project the local contract onto Groq's closed-object strict subset."""
    if "const" in node:
        return {"type": "string", "enum": [node["const"]]}
    if "properties" in node:
        return object_schema(**{key: provider_schema(value) for key, value in node["properties"].items()})
    if "items" in node:
        return {"type": "array", "items": provider_schema(node["items"])}
    if "enum" in node:
        return {"type": "string", "enum": node["enum"]}
    return {"type": node["type"]}


def strict_action_branches():
    branches = []
    for local in ACTION_SCHEMA["oneOf"]:
        fields = local["properties"]
        if fields["action"]["const"] == "investigate" and "input" not in fields:
            continue  # The nullable input below covers ordinary interactions.
        branch = provider_schema(local)
        if "input" in fields:
            branch["properties"]["input"]["type"] = ["object", "null"]
        branches.append(branch)
    return branches


STRICT_FORMAT = {"type": "json_schema", "json_schema": {
    "name": "agent_action", "strict": True,
    "schema": object_schema(proposal={"anyOf": strict_action_branches()})}}


def parse_action(content, secret, wrapped=False):
    if not isinstance(content, str) or len(content) > 8192:
        raise DecisionError("The provider returned an incomplete or oversized action.")
    if not wrapped:
        # Some OpenAI-compatible providers fence JSON despite a JSON-object request.
        # Unwrapping a single fence still leaves every schema check in force below.
        text = content.strip()
        if text.startswith("```") and text.endswith("```") and len(text.splitlines()) >= 3:
            content = "\n".join(text.splitlines()[1:-1])
    def reject_number(value):
        raise ValueError
    def unique_keys(pairs):
        result = dict(pairs)
        if len(result) != len(pairs):
            raise ValueError
        return result
    try:
        action = json.loads(content, parse_float=reject_number, parse_constant=reject_number,
                            object_pairs_hook=unique_keys)
    except (ValueError, RecursionError):
        raise DecisionError("Groq returned invalid action JSON.") from None
    if wrapped and isinstance(action, dict) and set(action) == {"proposal"}:
        action = action["proposal"]
        if isinstance(action, dict) and action.get("action") == "investigate":
            if "input" not in action:
                raise DecisionError("Groq omitted the required interaction input.")
            if action["input"] is None:
                del action["input"]
    elif wrapped:
        raise DecisionError("Groq returned an invalid action envelope.")
    if not valid_action(action):
        raise DecisionError("Groq returned an action outside the action schema.")
    for value in (action.get("text", ""), action.get("target", "")):
        if any((ord(c) < 32 and c not in "\n\t") or 0xd800 <= ord(c) <= 0xdfff for c in value):
            raise DecisionError("Groq returned an invalid text character.")
    # Check decoded strings as JSON can escape individual characters.
    decoded = json.dumps(action, ensure_ascii=False)
    if (secret and secret in decoded) or re.search(r"authorization\s*:|bearer\s+\S+|gsk_[A-Za-z0-9]+", decoded, re.I):
        raise DecisionError("Groq returned credential-like content. Proposal discarded.")
    return action
