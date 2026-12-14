"""The one place Arrawi talks to a model.

Every model step (the analyst, the writer, the documenter and redraw(prompt=...)) fills in a form (a JSON schema),
goes through call() below, and code checks the answer. The settings live here and are changed with arrawi.use().

    arrawi.use(model="claude-sonnet-5-5")                # a stronger, dearer model than the default
    arrawi.use(key="MY_KEY")                             # the NAME of the environment variable that holds your key
    arrawi.use(model=my_function)                        # any function (system, message, schema) -> dict, for tests

Adding a provider: write one function like _anthropic(system, message, schema, max_tokens) -> (reply, usage)
and add it to PROVIDERS at the bottom of this file. Nothing else changes.
"""
import inspect
import json
import os
import re
import time

from .forms import form_problems
from .problem import ArrawiProblem

SETTINGS = {"model": "claude-haiku-5-5", "provider": "anthropic", "key": "ANTHROPIC_API_KEY", "effort": "low"}
EFFORTS = ("low", "medium", "high", "xhigh", "max")
_VARIABLE_NAME = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")
MAX_TOKENS = 16000        # room for the model's thinking as well as the filled-in form


def use(model=None, provider=None, key=None, effort=None):
    """Choose the model. key is the NAME of the environment variable that holds your key, never the key itself.

    arrawi.use(model="claude-haiku-5-5")                the default: the cheapest
    arrawi.use(model="claude-opus-5-5")                 stronger, and much dearer
    arrawi.use(model=my_function)                       a function (system, message, schema) -> dict, for tests or replays
    """
    new = dict(SETTINGS)                                     # everything is checked on a copy first: a call that is refused
    if callable(model):                                      # changes nothing
        new["function"] = model
        new["model"] = getattr(model, "name", "your own function")
    elif model is not None:
        if not isinstance(model, str) or not model.strip():
            raise ArrawiProblem("model= takes the name of a model, such as \"claude-haiku-5-5\".")
        new.pop("function", None)
        new["model"] = str(model)
    if provider is not None:
        if str(provider).lower() not in PROVIDERS:
            raise ArrawiProblem(f"provider={provider!r} is not one Arrawi can call yet. It can call: {', '.join(PROVIDERS)}.")
        new["provider"] = str(provider).lower()
    if key is not None:
        name = key.strip() if isinstance(key, str) else ""
        if not _VARIABLE_NAME.fullmatch(name) or name.lower().startswith(("sk-", "sk_ant")) or len(name) > 64:
            raise ArrawiProblem("key= takes the NAME of an environment variable, not the key itself. "
                                "Put the key in an environment variable, for example ANTHROPIC_API_KEY, and write key=\"ANTHROPIC_API_KEY\".")
        new["key"] = name
    if effort is not None:
        if str(effort).lower() not in EFFORTS:
            raise ArrawiProblem(f"effort={effort!r} is not one the model takes. Use one of: {', '.join(EFFORTS)}.")
        new["effort"] = str(effort).lower()
    SETTINGS.clear()
    SETTINGS.update(new)
    return settings()


def settings():
    """The settings a card records. Never the key, only the name of its variable."""
    return {k: v for k, v in SETTINGS.items() if k != "function"}


def _key():
    key = os.environ.get(SETTINGS["key"])
    if not key:
        raise ArrawiProblem(f"there is no key in the environment variable {SETTINGS['key']}. "
                            f"Set it first, for example os.environ[\"{SETTINGS['key']}\"] = \"...\", or choose another with arrawi.use(key=...).")
    return key


def _anthropic(system, message, schema, max_tokens):
    try:
        import anthropic
    except ImportError as problem:
        raise ArrawiProblem("Arrawi needs the anthropic package to ask a model: pip install anthropic") from problem
    client = anthropic.Anthropic(api_key=_key())
    try:
        response = client.messages.create(
            model=SETTINGS["model"], max_tokens=max_tokens, system=system,
            messages=[{"role": "user", "content": message}],
            output_config={"effort": SETTINGS.get("effort", "low"), "format": {"type": "json_schema", "schema": schema}},
        )
    except anthropic.AuthenticationError as problem:
        raise ArrawiProblem(f"the key in {SETTINGS['key']} was not accepted. Check it and try again.") from problem
    except anthropic.NotFoundError as problem:
        raise ArrawiProblem(f"the model {SETTINGS['model']!r} was not found. Check the name in arrawi.use(model=...).") from problem
    except anthropic.PermissionDeniedError as problem:
        raise ArrawiProblem(f"the key in {SETTINGS['key']} may not use the model {SETTINGS['model']!r}. Check the key's access.") from problem
    except anthropic.RateLimitError as problem:
        raise ArrawiProblem("the model is busy or the key has reached its limit. Wait a minute and ask again.") from problem
    except anthropic.BadRequestError as problem:
        raise ArrawiProblem(f"the model did not accept the request: {getattr(problem, 'message', problem)}") from problem
    except anthropic.APIStatusError as problem:
        raise ArrawiProblem(f"the model's service had a problem ({problem.status_code}). Wait a minute and ask again.") from problem
    except anthropic.APITimeoutError as problem:
        raise ArrawiProblem("the model took too long to answer. Wait a minute and ask again.") from problem
    except anthropic.APIConnectionError as problem:
        raise ArrawiProblem("Arrawi could not reach the model. Check the internet connection.") from problem
    if response.stop_reason == "refusal":
        raise ArrawiProblem("the model declined this request.")
    if response.stop_reason == "max_tokens":
        raise ArrawiProblem("the model's answer was cut off before the end. Ask a narrower question.")
    text = next((block.text for block in response.content if block.type == "text"), "")
    try:
        reply = json.loads(text)
    except ValueError as problem:
        raise ArrawiProblem("the model's answer was not a filled-in form. Ask again.") from problem
    usage = {"input_tokens": response.usage.input_tokens, "output_tokens": response.usage.output_tokens}
    return reply, usage


def _takes_step(function):
    try:
        parameters = inspect.signature(function).parameters.values()
    except (TypeError, ValueError):
        return False
    return any(p.name == "step" or p.kind is p.VAR_KEYWORD for p in parameters)


def call(step, system, message, schema, max_tokens=MAX_TOKENS, function=None):
    """One model step. Returns (reply, record), where record is what the card keeps in its log.

    step       which step is asking: "analyst", "writer", "documenter", "redraw" or "narrator"
    function   a stand-in for the model for this one call (else the one set with arrawi.use)
    A stand-in function is called as function(system, message, schema), with step=step as well if it takes step.
    """
    problems = form_problems(schema)
    if problems:
        raise ArrawiProblem(f"Arrawi built a form for the {step} step that the model's service would refuse: {problems[0]}. "
                            "This is a fault in Arrawi; please report it.")
    started = time.time()
    function = function or SETTINGS.get("function")
    if function is not None:
        reply = function(system, message, schema, step=step) if _takes_step(function) else function(system, message, schema)
        usage = None
        if isinstance(reply, tuple):
            reply, usage = reply
        name = getattr(function, "name", "your own function")
    else:
        reply, usage = PROVIDERS[SETTINGS["provider"]](system, message, schema, max_tokens)
        name = SETTINGS["model"]
    if not isinstance(reply, dict):
        raise ArrawiProblem(f"the {step} step's answer was not a filled-in form. Ask again.")
    record = {"step": step, "model": name, "seconds": round(time.time() - started, 2),
              "system": system, "message": message, "reply": reply}
    if usage:
        record["tokens"] = usage
    return reply, record


# The providers Arrawi can call. Each is a function (system, message, schema, max_tokens) -> (reply, usage).
PROVIDERS = {"anthropic": _anthropic}
