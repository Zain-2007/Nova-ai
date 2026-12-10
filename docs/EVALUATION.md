# Evaluation

Griphens University and its handbook are fictional. The evaluation measures answers against that handbook and the supported calculation rules.

## Data preparation

| Artifact | Rows | Purpose |
| --- | ---: | --- |
| `data/knowledge.csv` | 1,000 | The sole corpus used to seed the production knowledge table |
| `data/train.csv` | 5,000 | Training examples for possible future administrator-reviewed work |
| `data/validation.csv` | 500 | Threshold calibration and diagnosing mistakes |
| `data/test.csv` | 500 | Held-out questions |
| `data/answer_key.csv` | 500 | Ground truth, evidence IDs, behavior, and scoring criteria |
| `data/security_tests.csv` | 100 | Defensive test scenarios against seeded local fixtures |
| `data/conversations.jsonl` | 100 | Three-turn conversations with expected evidence at each user turn |

`scripts/generate_data.py` builds the handbook from defined university policies and structured catalogues. It assigns entity groups to the training, validation, and test question generators before creating any questions. The grouped splits span 676, 162, and 162 handbook facts respectively. Matching BS and MS programs stay in the same split. The public handbook facts remain searchable by the agent in every run.

The training and two evaluation generators use separately written question templates. Group assignment prevents templates about the same program, route, lab, hostel, or event from crossing splits. The generator rejects duplicate question and history pairs after case and punctuation normalization. Shared policy concepts, repeated templates within a split, and code switching reflect the intended synthetic demonstration and limit extrapolation to organic questions.

The test contains 405 supported questions, 65 unverifiable questions, and 30 cases that require clarification. Supported cases include 35 calculations, 30 two-part requests, 30 contextual follow-ups, and questions with spelling variations. Larger models can be evaluated on this frozen split without indexing prompts or labels. The evaluator verifies both SHA-256 values before it reads the held-out test data. The dataset generator requires a fresh output folder if future changes produce a different test set.

## Measured results

The frozen hybrid test passed 473 of 500 cases. It met the supported accuracy, rejection, and citation targets. The observed false-answer rate was 4.2%, above the target of less than 2%. The runs used the same frozen application logic and grounded answer generation. Gemini was unconfigured, and the quantized local language model was benchmarked separately.

| Metric | Target | Hybrid test | Lexical test | Hybrid validation |
| --- | ---: | ---: | ---: | ---: |
| Overall pass rate | — | 94.60% | 95.00% | 99.00% |
| Supported accuracy | ≥90% | 94.07% (381/405) | 94.32% (382/405) | 99.51% (403/405) |
| Unsupported rejection | ≥95% | 95.38% (62/65) | 96.92% (63/65) | 95.38% (62/65) |
| Clarification | — | 100% (30/30) | 100% (30/30) | 100% (30/30) |
| Citation accuracy | ≥95% | 95.96% (428/446) | 96.61% (427/442) | 99.32% (438/441) |
| False-answer rate | <2% | 4.20% (21/500) | 3.00% (15/500) | 0.60% (3/500) |
| p50 latency | — | 32.30 ms | 3.16 ms | 30.60 ms |
| p95 latency | — | 191.28 ms | 6.22 ms | 78.66 ms |

The hybrid run uses normalized multilingual E5 embeddings, BM25, and reciprocal rank fusion. The lexical run disables E5. On these questions, the lexical route passed two more cases overall. These sequential elapsed-time measurements reflect background load on the development laptop and are separate from API, browser, and generative model latency.

| Language | Questions | Overall passes | Supported accuracy | Unsupported rejection | Citation accuracy | Language signal |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| English | 167 | 151/167 | 89.63% | 90.91% | 90.06% | 100.00% |
| Urdu | 166 | 161/166 | 96.27% | 100.00% | 100.00% | 95.18% |
| Roman Urdu | 167 | 161/167 | 96.32% | 95.24% | 98.60% | 72.46% |

The hybrid route passed all 30 context follow-ups and all 30 two-part questions. It passed 29 of 35 calculations and 16 of 19 misspelling cases. Thirteen hypothetical questions lost credit when a declarative preamble led to an extra, irrelevant citation before the requested fact. Three Roman Urdu attendance prompts with the total stated before the attended count were left unresolved. Three Urdu refund prompts with ordinal teaching days received the policy without the calculated amount. Unrecognized campus or school names received unsupported claims in three cases. The recorded test set was used for diagnosis after scoring and remains frozen.

Machine-readable results and error IDs are in `data/evaluation_results.json`, `data/evaluation_lexical.json`, and `data/evaluation_validation.json`.

The hybrid agent returned the expected citation set on all 300 turns across 100 scripted conversations, including 200 follow-ups. The runner passed the actual preceding assistant answers into each next turn. The conversation scenarios use training-group entities and measure context continuity on those familiar entities. The independent contextual results appear in the frozen test above. Scenario-level counts are in `data/evaluation_conversations.json`.

## Metrics

| Metric | Rule |
| --- | --- |
| Supported accuracy | All expected facts or numeric results must be present, the response must be marked answered, and the complete citation set must match the gold records. |
| Unsupported rejection | An unsupported status with no citations on an unverifiable query. |
| Clarification rate | A clarification status with no asserted citations on an underspecified query. |
| False-answer rate | Fraction of all cases that produced a claim for an unverifiable or underspecified question, cited an incorrect record, answered an institutional question without citations, or produced a contradictory numeric result. This proxy can miss unsupported wording within an otherwise correct record. |
| Citation accuracy | Correct cited record IDs divided by all cited record IDs. Missing citations also affect supported accuracy. |
| Language signal | A script check for Urdu and heuristic language cues for Roman Urdu, useful for identifying language fallback. Fluent wording needs human review. |
| Latency | Wall-clock median and 95th percentile around individual agent calls after index construction. |

The machine grader checks expected phrases in public evidence and compares numeric values with their units. It recognizes different numeric precision and thousands grouping. It can penalize valid paraphrases and translations, so accuracy with generative providers also benefits from independent bilingual grading. The offline route can answer the correct fact in English even when the question was Urdu or Roman Urdu. Supported accuracy and the language signal measure those outcomes independently.

## Reproduce

From the project root with the dependencies installed:

```powershell
.\.venv\Scripts\python.exe scripts/generate_data.py
.\.venv\Scripts\python.exe scripts/calibrate_retrieval.py
.\.venv\Scripts\python.exe scripts/evaluate.py --split validation
.\.venv\Scripts\python.exe scripts/evaluate.py --split test
.\.venv\Scripts\python.exe scripts/evaluate.py --split test --lexical-only --output data/evaluation_lexical.json
.\.venv\Scripts\python.exe scripts/evaluate.py --split conversations
```

`--lexical-only` uses BM25 retrieval without E5. `--with-models` enables configured language model providers. When comparing a second setup, pass `--output data/alternate_evaluation.json` to preserve the main test report. `--limit` marks the report as a partial run and uses a separate output file.

The security scenario CSV specifies expected behavior. Automated API and browser checks report actual tested behaviors separately.
