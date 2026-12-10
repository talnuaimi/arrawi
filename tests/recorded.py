"""A stand-in for the model in tests: recorded sample replies, not live model output.

    arrawi.use(model=Recorded("tests/recorded_ask_replies.json"))
"""
import json
import re


class Recorded:
    name = "recorded sample replies"

    def __init__(self, path):
        with open(path, encoding="utf-8") as file:
            self.replies = json.load(file)
        self.calls = {}
        self.chart_replies = None

    def key(self, step, message):
        """Replies are found by the step and the question, never by the wording of the instructions,
        so a better prompt does not break the tests."""
        if step == "analyst":
            question = re.search(r"^Question: (.*)$", message, re.M).group(1).strip()
            change = re.search(r"^The person asks for this change: (.*)$", message, re.M)
            return f"analyst|{question}|{change.group(1).strip() if change else ''}"
        if step == "writer":
            question = re.search(r"^Question: (.*)$", message, re.M).group(1).strip()
            lang = "ar" if re.search(r"^Answer in: .*Arabic", message, re.M) else "en"
            extra = "|off" if "registration_type = 'Off-Plan'" in message else ""
            return f"writer|{question}|{lang}{extra}"
        if step == "documenter":
            return "documenter"
        request = message.split("Request: ", 1)[-1].split("\n", 1)[0].strip()
        return f"chart|{request}"

    def __call__(self, system, message, schema, step=None):
        key = self.key(step, message)
        self.calls[key] = self.calls.get(key, 0) + 1
        found = self.replies.get(key)
        if found is None:
            raise KeyError(f"no recorded reply for {key!r}")
        if isinstance(found, list):
            return found[min(self.calls[key], len(found)) - 1]
        return found
