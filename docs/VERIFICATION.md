# Local verification

The Windows test machine had an Intel Core i7-1185G7 with 4 physical cores and 8 logical processors, 15.7 GB RAM, and integrated Iris Xe graphics. Python 3.14.10 and Node.js 26.15.0 were available. The ONNX encoder and llama.cpp ran on CPU. Hugging Face, PyPI, npm, and GitHub were reachable. Large model transfers were slow and benefited from parallel ranges.

| Command or check | Result |
| --- | --- |
| `python -m scripts.init_db --db data/nova.sqlite3` | 1,000 seeded records. SQLite integrity and foreign-key checks passed. |
| `setup.bat` from a fresh extraction | Exit code 0. Created its own Python environment, restored the npm lockfile, and initialized the seed database. |
| `python -m pytest backend/tests -q` | 16 tests passed in the development and clean Python environments. |
| `python -m bandit -r backend/app scripts` | Zero findings. The launcher and downloader annotate fixed, shell-free subprocess calls. |
| `python -m pip_audit -r requirements.txt` | Zero reported vulnerabilities across the 43 resolved runtime packages. |
| `npm --prefix frontend audit` | Zero reported vulnerabilities. |
| `npm --prefix frontend run build` | Production build succeeded. |
| `npm --prefix frontend run test:browser` | 2 Chrome tests passed against live services. Covered registration, login, logout, streamed calculations and citations, feedback, edit and regeneration, history, and mobile layout. |
| `test.bat` | Exit code 0 with both services running. |
| `run.bat` | Vite served port 5173, FastAPI served port 8000, and the protected llama.cpp runtime served port 8091. A request without the local model key received HTTP 401 from its model endpoint. |
| Frozen retrieval and context evaluation | 500 held-out questions and 300 actual conversation turns. Detailed results appear in the evaluation report. |

The live Gemini route requires a configured key. Automated tests exercised model discovery, Flash selection and provider failure with local mock responses as fixtures. The production application used real retrieval and local inference.

## CPU model benchmark

The same eight short evidence and structured-response checks were run on both quantized models through llama.cpp with four CPU threads and a 2,048-token context. The process RSS was sampled after each response.

| Model | Checks passed | Median request | Peak sampled RSS |
| --- | ---: | ---: | ---: |
| Qwen2.5-1.5B-Instruct Q4_K_M | 7/8 | 735 ms | 1,676.60 MiB |
| SmolLM2-135M-Instruct Q4_K_M | 1/8 | 631 ms | 207.71 MiB |

Qwen was selected for its higher score and acceptable memory use on the laptop. It returned an incomplete answer on one Roman Urdu check. Results on this short model benchmark are separate from the 500-question retrieval evaluation. The smaller model stays opt-in because of its measured accuracy.

The live application generated a poem through the authenticated Qwen route in 8.5 seconds. A separate Urdu tuition request returned PKR 125,000 with citation NOVA-0041 in 3.8 seconds. The grounded route used an Urdu heading and preserved the source details in English after translation verification.

[Qwen results](offline_benchmark.json) · [SmolLM2 results](offline_benchmark_small.json)

[Evaluation report](EVALUATION.md) · [Bandit output](bandit.json) · [Python dependency audit](pip_audit.json) · [npm dependency audit](npm_audit.json)

