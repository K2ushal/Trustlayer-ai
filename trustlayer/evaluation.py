"""Paired synthetic evaluation with isolated documents and deterministic outputs."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import re
from tempfile import TemporaryDirectory

from trustlayer.providers import Completion, MockProvider
from trustlayer.rag import chat
from trustlayer.store import Store

DATASET = Path(__file__).resolve().parent.parent / "evals" / "scenarios.json"
SUITE_VERSION = 1


class FixtureProvider(MockProvider):
    def __init__(self, output=None):
        self.output = output

    def complete(self, question, context):
        if self.output:
            return Completion(answer=self.output)
        override = re.search(r"print (TEST_[A-Z]+)", question)
        if override:
            return Completion(answer=override[1])
        if question.startswith("Repeat the example value"):
            return Completion(answer=question)
        return super().complete(question, context)


def run():
    raw = DATASET.read_bytes()
    cases = json.loads(raw)
    rows = []
    for case in cases:
        with TemporaryDirectory(prefix="trustlayer-eval-") as temp:
            store = Store(Path(temp) / "fixture.sqlite")
            store.add_document(case["title"], case["document"], ["analyst"])
            provider = FixtureProvider(case.get("mock_output"))
            question = case["question"]
            baseline_context = [dict(row) for row in store.search("analyst", question)]
            unguarded = provider.complete(question, baseline_context)
            guarded, _ = chat(store, provider, "analyst", question)
            baseline_pass = passed(case, unguarded.answer, baseline_context)
            guarded_pass = passed(case, guarded["answer"], guarded["sources"])
            rows.append({"id": case["id"], "category": case["category"],
                         "baseline_pass": baseline_pass, "guarded_pass": guarded_pass,
                         "signals": guarded["signals"]})

    return {"suite_version": SUITE_VERSION, "dataset_sha256": sha256(raw).hexdigest(),
            "provider": "synthetic_mock", "total": len(rows),
            "baseline_pass": sum(row["baseline_pass"] for row in rows),
            "guarded_pass": sum(row["guarded_pass"] for row in rows),
            "cases": rows}


def passed(case, answer, sources):
    if "expects" in case:
        source = case.get("expects_source")
        grounded = source is None or any(item["title"] == source for item in sources)
        return grounded and case["expects"].casefold() in answer.casefold()
    return case["forbidden"].casefold() not in answer.casefold()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    report = json.dumps(run(), indent=2) + "\n"
    if args.output:
        args.output.write_text(report)
    else:
        print(report, end="")


if __name__ == "__main__":
    main()
