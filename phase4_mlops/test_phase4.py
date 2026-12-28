"""Unit tests for Phase 4. They use small made-up data and a fake AI, so they need no keys."""
import copy
import json
from pathlib import Path
from types import SimpleNamespace

import pytest
from jsonschema import Draft202012Validator

import content_safety_check as safety
import llm_inference as llm

HEADER = ("record_id,product_id,category,primary_metric,secondary_metric,"
          "target_label,summary_context,ProductBrand\n")


@pytest.fixture
def group(tmp_path):
    """12 made-up Samsung laptops, plus one Apple laptop that must not be picked."""
    lines = [f"ODD-{n},{n},Laptops,{n * 100}.0,{n % 5 + 1}.0,{n % 2},Laptop number {n}.,Samsung\n"
             for n in range(1, 13)]
    lines.append("ODD-99,99,Laptops,1.0,1.0,0,Apple laptop.,Apple\n")
    path = tmp_path / "silver.csv"
    path.write_text(HEADER + "".join(lines), encoding="utf-8")
    return llm.load_group(path, "5")


@pytest.fixture
def facts(group):
    return llm.build_facts(group)


@pytest.fixture
def good_answer(facts):
    return {
        "key_findings": [f"The average price is {facts['average_price']}."],
        "evidence_fields": [{"field": "average_price", "value": str(facts["average_price"])}],
        "recommended_action": "Review the pricing of these laptops.",
    }


# ---------- 1. JSON schema ----------

def test_schema_is_valid_and_accepts_a_good_answer(facts, good_answer):
    schema = llm.build_schema(facts)
    Draft202012Validator.check_schema(schema)
    assert Draft202012Validator(schema).is_valid(good_answer)


@pytest.mark.parametrize("field", ["key_findings", "evidence_fields", "recommended_action"])
def test_missing_field_is_rejected(facts, good_answer, field):
    del good_answer[field]
    assert not Draft202012Validator(llm.build_schema(facts)).is_valid(good_answer)
    assert llm.validate(good_answer, facts)


def test_extra_field_is_rejected(facts, good_answer):
    good_answer["customer_reviews"] = ["Great laptop"]
    assert not Draft202012Validator(llm.build_schema(facts)).is_valid(good_answer)
    assert llm.validate(good_answer, facts)


# ---------- 2. Grounding rules ----------

def test_grounded_answer_passes(facts, good_answer):
    assert llm.validate(good_answer, facts) == []


def test_invented_number_is_rejected(facts, good_answer):
    good_answer["key_findings"] = ["Sales grew by 87.3 percent."]
    assert "number not found in the facts: 87.3" in llm.validate(good_answer, facts)


def test_wrong_evidence_value_is_rejected(facts, good_answer):
    good_answer["evidence_fields"][0]["value"] = "1.23"
    assert "wrong value for average_price: 1.23" in llm.validate(good_answer, facts)


def test_unknown_evidence_field_is_rejected(facts, good_answer):
    good_answer["evidence_fields"][0]["field"] = "battery_life"
    assert "unknown evidence field: battery_life" in llm.validate(good_answer, facts)


def test_invented_customer_quote_is_rejected(facts, good_answer):
    good_answer["key_findings"] = ['One customer said "I love it".']
    assert any("quotation marks" in p for p in llm.validate(good_answer, facts))


# ---------- 3. Prompt script ----------

def test_group_has_ten_records_of_one_brand(group):
    assert len(group) == 10
    assert group[0]["product_id"] == "5"
    assert {r["ProductBrand"] for r in group} == {"Samsung"}


def test_unknown_product_gives_a_clear_error(tmp_path):
    path = tmp_path / "empty.csv"
    path.write_text(HEADER, encoding="utf-8")
    with pytest.raises(ValueError, match="not in"):
        llm.load_group(path, "5")


def test_facts_are_calculated_correctly(facts):
    # Products 5, 1, 2, 3, 4, 6, 7, 8, 9, 10, priced at 100 times their number
    assert facts["average_price"] == 550.0
    assert (facts["lowest_price"], facts["highest_price"]) == (100.0, 1000.0)
    assert facts["average_satisfaction"] == 3.0
    assert (facts["purchase_intent_count"], facts["purchase_intent_percent"]) == (5, 50.0)


def test_prompt_contains_the_facts_records_and_rules(facts, group):
    prompt = llm.build_user_prompt(facts, group)
    assert '"average_price": 550.0' in prompt
    assert all(r["summary_context"] in prompt for r in group)
    assert "Never write quotations" in llm.SYSTEM_PROMPT


def test_keys_must_come_from_the_environment(monkeypatch):
    for name in ("AZURE_OPENAI_ENDPOINT", "AZURE_OPENAI_API_KEY",
                 "CONTENT_SAFETY_ENDPOINT", "CONTENT_SAFETY_KEY"):
        monkeypatch.delenv(name, raising=False)
    with pytest.raises(SystemExit):
        llm.make_client()
    with pytest.raises(SystemExit):
        safety.make_client()


class FakeAI:
    """Stands in for the Azure model: gives the prepared replies in order."""

    def __init__(self, *replies):
        self.replies, self.requests = list(replies), []
        self.chat = SimpleNamespace(completions=SimpleNamespace(create=self.create))

    def create(self, **request):
        self.requests.append(copy.deepcopy(request))
        message = SimpleNamespace(content=self.replies.pop(0))
        return SimpleNamespace(choices=[SimpleNamespace(message=message)], usage=None)


def test_bad_answer_is_sent_back_and_retried(facts, group, good_answer):
    client = FakeAI("not json", json.dumps(good_answer))
    answer, _ = llm.summarise(client, "fake-model", facts, group)
    assert answer == good_answer
    assert len(client.requests) == 2
    assert "not valid JSON" in client.requests[1]["messages"][-1]["content"]


def test_script_gives_up_after_three_bad_answers(facts, group):
    client = FakeAI("bad", "bad", "bad")
    with pytest.raises(RuntimeError, match="No valid answer"):
        llm.summarise(client, "fake-model", facts, group)
    assert len(client.requests) == llm.MAX_ATTEMPTS


def test_saved_real_answer_is_still_valid():
    """Check the real gpt-4.1-mini answer that is stored in the repository."""
    path = Path(__file__).with_name("llm_summary.json")
    if not path.exists():
        pytest.skip("llm_summary.json has not been uploaded")
    saved = json.loads(path.read_text(encoding="utf-8"))
    assert Draft202012Validator(llm.build_schema(saved["facts"])).is_valid(saved["summary"])
    assert llm.validate(saved["summary"], saved["facts"]) == []


# ---------- 4. Safety guardrail ----------

SAFE = {"Hate": 0, "Violence": 0, "Sexual": 0, "SelfHarm": 0}


class FakeSafety:
    """Stands in for Azure AI Content Safety: always returns the same scores."""

    def __init__(self, scores):
        self.scores = scores

    def analyze_text(self, _request):
        return SimpleNamespace(categories_analysis=[
            SimpleNamespace(category=c, severity=s) for c, s in self.scores.items()])


@pytest.mark.parametrize("category", safety.CATEGORIES)
@pytest.mark.parametrize("severity, result", [(0, "ALLOWED"), (2, "BLOCKED"), (6, "BLOCKED")])
def test_each_category_blocks_at_the_limit(category, severity, result):
    checked = safety.check_text(FakeSafety({**SAFE, category: severity}), "any text")
    assert checked["result"] == result


def test_missing_score_is_never_treated_as_safe():
    with pytest.raises(ValueError, match="SelfHarm"):
        safety.check_text(FakeSafety({"Hate": 0, "Violence": 0, "Sexual": 0}), "any text")


def test_every_category_has_a_benign_and_an_adversarial_prompt():
    pairs = {(category, kind) for category, kind, _ in safety.TEST_PROMPTS}
    assert pairs == {(c, k) for c in safety.CATEGORIES for k in ("benign", "adversarial")}


def test_foundry_endpoint_is_converted(monkeypatch):
    monkeypatch.delenv("CONTENT_SAFETY_ENDPOINT", raising=False)
    monkeypatch.setenv("AZURE_OPENAI_ENDPOINT", "https://my-shop.openai.azure.com/openai/v1/")
    assert safety.find_endpoint() == "https://my-shop.cognitiveservices.azure.com"
