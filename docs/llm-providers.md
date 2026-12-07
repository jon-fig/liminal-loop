# LLM providers and experiments

## Configure a live provider

From the checkout, copy the example and open the new local file in your editor:

```sh
cp .env.example .env
```

Set `CONTROLLER_MODE=llm` and enter an API key for the selected provider. Run `liminal-loop` from the directory containing `.env`. The viewer starts paused; press **N** for one request from Jay, select **LLM** to see its result, then press **Space** to let the experiment run. Use `CONTROLLER_MODE=deterministic liminal-loop --headless 100` for an offline run even when your file selects a provider.

The CLI reads `.env` in its working directory with python-dotenv. Exported environment variables take precedence. The tracked `.env.example` has an empty key. Local credential files are ignored by Git.

| Variable | Default | Purpose |
| --- | --- | --- |
| `CONTROLLER_MODE` | `deterministic` | Select `llm` for the participants |
| `LLM_PROVIDER` | `groq` | Select `groq`, `nvidia` or `gemini` |
| `GROQ_API_KEY` | empty | Required when `LLM_PROVIDER=groq` |
| `NVIDIA_API_KEY` | empty | Required when `LLM_PROVIDER=nvidia` |
| `GEMINI_API_KEY` | empty | Required when `LLM_PROVIDER=gemini` |
| `LLM_MODEL` | provider default | Exact model ID: `openai/gpt-oss-120b` on Groq, `meta/llama-3.3-70b-instruct` on NVIDIA NIM, `gemini-3.8-flash` on Gemini |
| `LLM_BASE_URL` | `https://api.groq.com/openai/v1` | HTTPS API base |
| `LLM_REASONING_EFFORT` | `low` on Groq GPT-OSS | low, medium, high, or default to omit the parameter |
| `LLM_RESPONSE_FORMAT` | `json_schema` on Groq GPT-OSS | Strict action envelope or explicit json_object mode |
| `LLM_TEMPERATURE` | `0.7` | Sampling temperature from 0 to 2 |
| `LLM_MAX_OUTPUT_TOKENS` | `1024` | Completion budget per request |
| `LLM_REQUEST_TIMEOUT` | `60` | Deadline in seconds for each network attempt |
| `LLM_MIN_REQUEST_INTERVAL` | `2` | Minimum seconds between request starts, shared by all agents |
| `LLM_MAX_RETRIES` | `2` | Additional attempts per decision, configurable from 0 to 10 |
| `LLM_TRACE_PATH` | empty | Optional JSONL file for one credential-free trace line per decision |

### Groq

Groq supports strict structured outputs on its GPT-OSS models. The client calls the OpenAI-compatible `/chat/completions` endpoint with tool use disabled and validates the returned JSON locally. Account access and rate limits vary. Authentication and unavailable-model errors pause the experiment on the same agent. See the [Groq model card](https://console.groq.com/docs/model/openai/gpt-oss-120b), [API reference](https://console.groq.com/docs/api-reference), and [account rate limits](https://console.groq.com/docs/rate-limits).

On the official Groq endpoint the app enables strict schemas and low effort by default for GPT-OSS 120B and 20B. For other model IDs or base URLs it defaults to JSON object mode and omits effort. Explicit incompatible selections fail during configuration. Strict mode uses a required `proposal` object containing one of three action verbs. Investigation requires a nullable `input` field on the strict wire format. Local validation enforces named targets, text limits and slot bounds, and the engine checks reachability and world state. The mode stays fixed through retries. See [Groq structured outputs](https://console.groq.com/docs/structured-outputs) and [reasoning controls](https://console.groq.com/docs/reasoning).

### NVIDIA NIM

Set `LLM_PROVIDER=nvidia` and fill `NVIDIA_API_KEY` from [build.nvidia.com](https://build.nvidia.com). `LLM_MODEL` accepts any NIM catalog id; `meta/llama-3.3-70b-instruct` is the default, and `meta/llama-3.1-8b-instruct` is a small alternative. The client posts to `https://integrate.api.nvidia.com/v1/chat/completions` with only `model`, `messages`, `temperature` and `max_tokens`, so Groq-only controls stay off. NIM therefore runs in `json_object` mode with local schema validation and the single corrective retry; choosing `LLM_RESPONSE_FORMAT=json_schema` or a reasoning effort fails at configuration rather than sending an unsupported parameter. NIM may not return rate-limit headers, so a 429 falls back to the configured backoff. Missing keys, rejected credentials and unknown models pause the experiment with NVIDIA NIM named in the message.

### Gemini

Set `LLM_PROVIDER=gemini` and fill `GEMINI_API_KEY` from [Google AI Studio](https://aistudio.google.com/apikey). The default model is `gemini-3.8-flash`; `LLM_MODEL` can select another Gemini API model that supports `generateContent`. In `.env`, set `LLM_MODEL=gemini-3.8-flash`, `LLM_BASE_URL=https://generativelanguage.googleapis.com/v1beta`, `LLM_RESPONSE_FORMAT=json_object` and `LLM_REASONING_EFFORT=default` because the checked-in example supplies Groq-specific values. The client sends the system rules as `systemInstruction`, conversation entries as Gemini `contents`, and authenticates with `x-goog-api-key`. It requests JSON MIME output and still validates each action locally. Groq-only schema and reasoning settings are not sent. Gemini usage metadata is mapped into the same input/output/total token counters used by the inspector.

## Request behavior and diagnostics

The scheduler pumps one async request between Pygame frames. Accepted multi-tile routes use one decision. Pausing, resetting, taking manual control or quitting cancels pending work and discards stale proposals. Temporary API failures, timeouts and malformed proposals have bounded retries with backoff. Groq's Retry-After deadline applies across all participants. A recognized structured-output failure (`json_validate_failed`, `output_parse_failed`) earns one corrective retry even when the retry budget is spent, and its original category stays in history. An exhausted daily quota is not retried: the entry names the window, limit and usage read from the error body, and the experiment pauses on the same employee with state intact. Minute and request windows keep their normal retry. Exhausting retries leaves the same employee next in line. Inspect **LLM**, then press **N** to retry once through the scheduler or **Space** to resume.

Requests include named regions and discovered fixture identifiers, the employee's readings and placement discoveries, up to eight heard messages, ten recent autobiographical entries, six environmental events and five action results. Only the engine can apply a proposal. Investigation automatically approaches a known fixture; an inaccessible target produces a failed in-world action.

Usage counts each request attempt, including retries. The input, output and total token counters use the fields Groq reports, including usage received with an unusable action. A request with missing usage adds zero reported tokens. Model reasoning and raw error bodies stay outside the simulation records.

The **LLM** inspector shows attempted, successful, failed and cancelled requests and the latest 24 attempts per participant. Success means a schema-valid model action. Reported totals include usage on invalid proposals. The average uses successful proposals with a reported total or both input and output counts. Cached input and reasoning output are subsets when supplied. Missing counts are unknown. Attempt latency covers the provider call and validation and excludes pacing. A rate-limit entry records safe numeric limit headers, retry delay and disposition. The global interval and Retry-After gate apply across participants. Account quotas vary. Historical TPM divides reported tokens by experiment wall time, including pauses, ending at the final escape.

The inspector shows the shared wait deadline, finish status and recent provider failures with safe identifiers and retry disposition. A validation error may include a bounded observation derived from the failed generation. Raw failed text stays private. In one earlier export, 14 of 15 JSON errors reached 1,024 output tokens; the export could not establish why each generation failed. Pacing addresses the separate 429 responses.

Open **Prompt** for the selected participant's latest sanitized outbound messages, including retry instructions. Scroll with the wheel or PgDn. Section sizes are serialized character counts. The inspector retains one prompt per agent up to 131,072 content characters. Larger requests show their size.

Set `LLM_TRACE_PATH` (for example `.trace/decisions.jsonl`) to append one JSON line per decision: agent, sequence, action, navigation goal, movement outcome, discoveries, prompt characters, reported tokens, latency and error category. Tracing is off by default, `.trace/` is ignored by Git, and credentials or raw provider bodies never enter the trace.

## Compare Groq decisions

For a small experiment use the following settings with your local API key:

```dotenv
CONTROLLER_MODE=llm
ACTIVE_AGENTS=jay
LLM_MODEL=openai/gpt-oss-120b
LLM_REASONING_EFFORT=low
LLM_RESPONSE_FORMAT=json_schema
LLM_MAX_OUTPUT_TOKENS=1024
LLM_MIN_REQUEST_INTERVAL=15
```

With the environment activated, run these commands separately when ready to spend tokens. Each starts fresh with the same Jay-only opening decision context. Keep model, temperature, interval, budget and retry count identical:

```bash
LLM_REASONING_EFFORT=default LLM_RESPONSE_FORMAT=json_object python tools/compare_decisions.py --live --decisions 1
LLM_REASONING_EFFORT=low LLM_RESPONSE_FORMAT=json_object python tools/compare_decisions.py --live --decisions 1
LLM_REASONING_EFFORT=low LLM_RESPONSE_FORMAT=json_schema python tools/compare_decisions.py --live --decisions 1
```

Repeat each arm to sample variation. Increase the same decision limit for each arm to compare first clue, first terminal attempt, current pattern, resets and escape. Later contexts diverge as agents make different decisions. The denominator counts engine results with `ok=true`. Wall latency includes pacing and retries. Local invalid responses include incomplete and malformed completions. Compare usage report coverage with attempted requests and reconcile missing error usage against a Groq export. Reported totals can undercount cost. Low effort may change puzzle progress and total experiment cost.
