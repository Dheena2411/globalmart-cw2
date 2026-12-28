"""Task 4.2: summarise 10 real product records with an LLM and check its JSON answer.

Every ProductID appears once in the Kaggle file, so one product has only one record.
The script therefore takes the selected product plus 9 others of the same category and brand.
"""
import csv
import json
import os
import re
import sys
from urllib.parse import urlparse

INPUT_FILE = "silver_clean.csv"
OUTPUT_FILE = "llm_summary.json"
DEFAULT_PRODUCT_ID = "5875"
GROUP_SIZE = 10
MAX_ATTEMPTS = 3

SYSTEM_PROMPT = """You are a retail data analyst. Use ONLY the facts and records provided.
Rules:
- Return JSON with key_findings, evidence_fields and recommended_action.
- Write 2 to 4 short key_findings and one recommended_action.
- In evidence_fields, list the facts you used and copy each value exactly.
- Only use numbers that appear in the facts. Do not calculate or estimate new ones.
- The data has no customer reviews. Never write quotations or claim what customers said.
- The group is a small sample of 10 records, so do not claim causes or general trends."""


def load_group(path, product_id):
    """Return the selected product and 9 others with the same category and brand."""
    with open(path, newline="", encoding="utf-8-sig") as f:
        rows = list(csv.DictReader(f))
    selected = next((r for r in rows if r["product_id"] == product_id), None)
    if selected is None:
        raise ValueError(f"product_id {product_id} is not in {path}")
    peers = [r for r in rows
             if r["category"] == selected["category"]
             and r["ProductBrand"] == selected["ProductBrand"]
             and r["product_id"] != product_id]
    peers.sort(key=lambda r: int(r["product_id"]))
    return [selected] + peers[:GROUP_SIZE - 1]


def build_facts(group):
    """Calculate the totals in Python, so the LLM never has to do the maths."""
    prices = [float(r["primary_metric"]) for r in group]
    scores = [float(r["secondary_metric"]) for r in group]
    intents = [int(r["target_label"]) for r in group]
    return {
        "selected_product_id": group[0]["product_id"],
        "category": group[0]["category"],
        "brand": group[0]["ProductBrand"],
        "record_count": len(group),
        "average_price": round(sum(prices) / len(prices), 2),
        "lowest_price": round(min(prices), 2),
        "highest_price": round(max(prices), 2),
        "average_satisfaction": round(sum(scores) / len(scores), 2),
        "purchase_intent_count": sum(intents),
        "purchase_intent_percent": round(100 * sum(intents) / len(intents), 1),
    }


def build_schema(facts):
    """The exact JSON shape the model has to return."""
    evidence = {
        "type": "object",
        "properties": {
            "field": {"type": "string", "enum": list(facts)},
            "value": {"type": "string"},
        },
        "required": ["field", "value"],
        "additionalProperties": False,
    }
    return {
        "type": "object",
        "properties": {
            "key_findings": {"type": "array", "items": {"type": "string"}},
            "evidence_fields": {"type": "array", "items": evidence},
            "recommended_action": {"type": "string"},
        },
        "required": ["key_findings", "evidence_fields", "recommended_action"],
        "additionalProperties": False,
    }


def build_user_prompt(facts, group):
    records = "\n".join(f"- {r['summary_context']}" for r in group)
    return (f"Facts (prices in the dataset's own currency unit, satisfaction from 1 to 5):\n"
            f"{json.dumps(facts, indent=2)}\n\nRecords:\n{records}")


def number_is_known(text, known):
    """True if the number equals a fact, allowing for rounding (2.1 matches 2.14)."""
    decimals = len(text.split(".")[1]) if "." in text else 0
    return any(abs(float(text) - k) <= 0.5 * 10 ** -decimals + 1e-9 for k in known)


def validate(answer, facts):
    """Return a list of problems. An empty list means the answer passed."""
    if not isinstance(answer, dict):
        return ["answer is not a JSON object"]
    expected = {"key_findings", "evidence_fields", "recommended_action"}
    if set(answer) != expected:
        return [f"keys should be {sorted(expected)}"]
    findings = answer["key_findings"]
    evidence = answer["evidence_fields"]
    action = answer["recommended_action"]
    if (not isinstance(findings, list) or not findings
            or not all(isinstance(f, str) and f.strip() for f in findings)):
        return ["key_findings must be a list of sentences"]
    if not isinstance(action, str) or not action.strip():
        return ["recommended_action must be a sentence"]
    if not isinstance(evidence, list) or not evidence:
        return ["evidence_fields must not be empty"]

    problems = []
    for item in evidence:
        if not isinstance(item, dict) or set(item) != {"field", "value"}:
            problems.append("each evidence item needs a field and a value")
        elif item["field"] not in facts:
            problems.append(f"unknown evidence field: {item['field']}")
        elif str(item["value"]) != str(facts[item["field"]]):
            problems.append(f"wrong value for {item['field']}: {item['value']}")

    text = " ".join(findings + [action])
    if re.search(r'["\u201c\u201d]', text):
        problems.append("quotation marks are not allowed, there are no reviews to quote")
    known = [float(v) for k, v in facts.items() if k not in ("category", "brand")]
    known += [1.0, 5.0]  # ends of the satisfaction scale
    for number in re.findall(r"\d+(?:\.\d+)?", re.sub(r"(?<=\d),(?=\d{3})", "", text)):
        if not number_is_known(number, known):
            problems.append(f"number not found in the facts: {number}")
    return problems


def make_client():
    """Read the endpoint and key from environment variables, never from the code."""
    endpoint = os.environ.get("AZURE_OPENAI_ENDPOINT", "").strip()
    key = os.environ.get("AZURE_OPENAI_API_KEY", "").strip()
    host = urlparse(endpoint).netloc
    if not host or not key:
        sys.exit("Set AZURE_OPENAI_ENDPOINT and AZURE_OPENAI_API_KEY first.")
    from openai import OpenAI  # imported here so unit tests don't need the package
    return OpenAI(base_url=f"https://{host}/openai/v1/", api_key=key)


def summarise(client, model, facts, group):
    """Ask the model, check the answer and retry with the problems if it fails."""
    messages = [{"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content": build_user_prompt(facts, group)}]
    response_format = {"type": "json_schema", "json_schema": {
        "name": "product_summary", "strict": True, "schema": build_schema(facts)}}
    problems = []
    for attempt in range(1, MAX_ATTEMPTS + 1):
        response = client.chat.completions.create(
            model=model, messages=messages, response_format=response_format,
            max_completion_tokens=4000)
        content = response.choices[0].message.content or ""
        try:
            answer = json.loads(content)
            problems = validate(answer, facts)
        except json.JSONDecodeError:
            answer, problems = None, ["the answer was empty or not valid JSON"]
        print(f"Attempt {attempt}: {'PASSED' if not problems else problems}")
        if not problems:
            return answer, response.usage
        messages += [{"role": "assistant", "content": content},
                     {"role": "user", "content": f"Fix these problems: {problems}"}]
    raise RuntimeError(f"No valid answer after {MAX_ATTEMPTS} attempts: {problems}")


def main():
    product_id = sys.argv[1] if len(sys.argv) > 1 else DEFAULT_PRODUCT_ID
    model = os.environ.get("AZURE_OPENAI_DEPLOYMENT", "gpt-5-mini")
    group = load_group(INPUT_FILE, product_id)
    facts = build_facts(group)
    print(f"Product {product_id}: {len(group)} {facts['brand']} {facts['category']} records")

    answer, usage = summarise(make_client(), model, facts, group)
    result = {"model": model, "record_ids": [r["record_id"] for r in group],
              "facts": facts, "summary": answer}
    with open(OUTPUT_FILE, "w", encoding="utf-8") as f:
        json.dump(result, f, indent=2)
    print(json.dumps(answer, indent=2))
    print(f"Tokens used: {usage.total_tokens}. Saved to {OUTPUT_FILE}")


if __name__ == "__main__":
    main()
