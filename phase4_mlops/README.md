# Phase 4: AutoML, LLM summary and safety checks

- `prepare_ml_data.py`: splits the data into 7,200 training and 1,800 test rows
- `llm_inference.py`: summarises 10 product records with gpt-4.1-mini and checks the JSON answer
- `llm_summary.json`: the saved, validated answer
- `content_safety_check.py`: tests safe and unsafe prompts with Azure AI Content Safety
- `content_safety_results.json`: the saved allowed/blocked results
- `test_phase4.py`: unit tests, run by `.github/workflows/evaluate.yml`

AutoML best model: VotingEnsemble. Test set: AUC weighted 0.949, F1 weighted 0.945. Validation: AUC 0.966, F1 0.963.
Keys are read from environment variables and are never stored in the code.
