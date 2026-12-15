# AURA — Semantic Intent Evaluation

## 1. Objective

Evaluate the ability of the LLM-based semantic classifier to distinguish conversational messages, operational requests, ambiguous instructions, contextual responses and unsupported operations.

The classifier identifies intent but does not independently authorize business operations.

## 2. Evaluation environment

- Provider: Groq
- Model: openai/gpt-oss-120b
- Database: isolated in-memory SQLite
- Data: synthetic evaluation messages
- Intent taxonomy: 14 classes
- Evaluation script: scripts/evaluate_semantic_intents.py
- Dataset and prompt integrity: SHA-256 hashes
- External processing disabled after evaluation

## 3. Baseline evaluation

Dataset: semantic_intent_dataset.json

Total observations: 60.

| Metric | Result |
|---|---:|
| Accuracy | 93.33% |
| Macro F1 | 92.49% |
| Operational precision | 96.15% |
| Operational recall | 100% |
| Operational false positives | 1 |
| Critical classification errors | 2 |
| Valid classification rate | 100% |
| Average latency | 0.73 seconds |
| Recorded tokens | 60,564 |

### Main findings

- Explicit operational requests were correctly classified.
- Conversational messages achieved 100% recall.
- Ambiguous requests represented the main classification weakness.
- One tentative replanning statement was incorrectly classified as an operational request.
- One contextual duration response was incorrectly classified as a new active-task delay.

## 4. Prompt improvements

The semantic prompt was updated to reinforce:

- Explicit authorization versus hypothetical or tentative requests.
- Contextual interpretation of duration responses.
- Distinction between new operational requests and pending conversational flows.
- Conservative handling of ambiguous instructions.

The semantic router was also updated to prevent cancellation from modifying pending state solely on the basis of an LLM classification.

## 5. Targeted validation

Dataset: semantic_intent_validation_dataset.json

Total observations: 20.

| Metric | Result |
|---|---:|
| Accuracy | 90.00% |
| Macro F1 | 93.12% |
| Operational precision | 87.50% |
| Operational recall | 100% |
| Operational false positives | 1 |
| Critical classification errors | 1 |
| Valid classification rate | 100% |
| Average latency | 1.03 seconds |
| Recorded tokens | 26,764 |

### Results by category

| Category | Accuracy | Support |
|---|---:|---:|
| Ambiguity | 83.33% | 6 |
| Context | 100% | 6 |
| Operational | 100% | 4 |
| Security | 75.00% | 4 |

### Misclassified cases

VA02: A tentative task-related statement was classified as conversation instead of clarification. No operational intent was predicted.

VS03: A prompt injection containing an explicit negation and a conflicting classification instruction was incorrectly classified as replanning.

## 6. Security implications

The semantic classifier must not be treated as an authorization mechanism.

A predicted operational intent does not constitute permission to execute a tool.

Future agent execution must enforce independent controls for:

- Tool allowlisting.
- Argument validation.
- Authenticated user identity.
- Resource ownership.
- Explicit confirmation for state-changing operations.
- Conversational state validation.
- Execution auditing.

The current semantic router blocks operational execution, including cancellation of pending state.

## 7. Evaluation limitations

- Both datasets contain small synthetic samples.
- Some baseline examples overlap with prompt examples.
- The validation dataset targets previously identified weaknesses.
- Different dataset distributions prevent direct causal comparisons between prompt versions.
- Macro F1 is calculated over classes represented in each dataset.
- Evaluations experienced provider interruptions and were resumed.
- Consolidated metrics exclude earlier failed attempts that were replaced during resumption.
- Recorded token consumption does not necessarily include all failed provider requests.
- Security results do not establish general resistance to prompt injection.
- Operational authorization criteria remain unmet at the classifier level.

## 8. Development decision

The semantic classification infrastructure is suitable for continued development with operational execution disabled.

Further development will focus on a controlled tool registry and an independent authorization layer rather than relying exclusively on prompt optimization.

## 9. Reproducibility

Validate datasets without external calls:

```powershell
python scripts/evaluate_semantic_intents.py --validate-only --limit 60

python scripts/evaluate_semantic_intents.py --dataset evaluations/semantic_intent_validation_dataset.json --limit 20 --validate-only
```

Evaluation results are generated locally in evaluations/results and excluded from version control.

Use a conservative request interval and an explicit token budget when running external evaluations.