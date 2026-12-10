# Griphens Nova

Griphens Nova is a local AI assistant for a fictional university. Its React console connects to a real FastAPI service and SQLite database. The assistant cites a synthetic handbook, applies deterministic university calculations, and can route language tasks to Gemini Flash or a loopback CPU model.

## Start on Windows

Use 64-bit Python 3.14 and Node.js 24 LTS or newer. Run these commands from the project folder.

~~~bat
setup.bat
run.bat
~~~

Open [the Nova console](http://localhost:5173). Register a user and try **What is BS CS tuition?**, **What is the library fine for a book seven days late?**, or **BS CS ki fees kitni hai?**

| Service | Address |
| --- | --- |
| React | http://localhost:5173 |
| FastAPI | http://localhost:8000 |
| Swagger | http://localhost:8000/docs |

The seed database contains 1,000 synthetic knowledge records and starts with no accounts. To create an administrator, use the following command. The script prompts for a password.

~~~bat
.venv\Scripts\python.exe -m scripts.init_db --admin-email admin@example.test
~~~

## Enable AI providers

For Gemini, set `GEMINI_API_KEY` in the project’s `.env` file. The server discovers eligible Gemini Flash models from the configured account and caches the ranking. API keys stay in backend configuration. The cloud provider receives redacted request text when invoked. Restart after editing `.env`. [Gemini Models API](https://ai.google.dev/api/models)

Download the E5 encoder for hybrid retrieval. Download the larger Qwen model for CPU reasoning or SmolLM2 for a compact English-oriented fallback.

~~~bat
.venv\Scripts\python.exe scripts\download_models.py encoder
.venv\Scripts\python.exe scripts\download_models.py offline
.venv\Scripts\python.exe scripts\download_models.py small
~~~

Pass `--workers 12` to the downloader to use resumable parallel HTTP ranges on a slow connection.

`run.bat` starts Qwen on loopback at port 8091 when installed and protects the local model API with a per-run key. The smaller model is an opt-in fallback via `NOVA_ALLOW_SMALL_MODEL=1`. The encoder and reasoning models are optional downloads. Without any model weights or Gemini, the application serves grounded knowledge, arithmetic, and policy tools through the lexical route. Full Urdu and Roman Urdu generation depends on model availability and verification. Grounded replies can preserve English details alongside a localized heading. [Multilingual E5 model card](https://huggingface.co/intfloat/multilingual-e5-small) · [Qwen GGUF model card](https://huggingface.co/Qwen/Qwen2.5-1.5B-Instruct-GGUF)

## Data and verification

~~~bat
test.bat
.venv\Scripts\python.exe scripts\evaluate.py
.venv\Scripts\python.exe scripts\evaluate.py --lexical-only --output data\evaluation_lexical.json
~~~

The evaluator verifies the frozen test checksum. Model-assisted evaluation is opt-in with `--with-models` because it can send redacted request text to a configured cloud provider. The included result records the measured configuration, denominators, test failures, and latency. Run `python scripts\generate_data.py --help` to see the dataset generation commands. The seed database loads only `knowledge.csv` and packaged evaluation summaries.

Keep Nova running before `test.bat` so the browser suite can connect to both services. Chrome is the default test browser. Set `NOVA_TEST_BROWSER=msedge` to use Edge.

- [Architecture](docs/ARCHITECTURE.md)
- [API and Postman](docs/API.md)
- [Security and deployment boundaries](docs/SECURITY.md)
- [Evaluation methodology and results](docs/EVALUATION.md)
- [Local build and test verification](docs/VERIFICATION.md)

All Griphens University names, fees, policies, dates, and records in this project are fictional.

