# GoldRateInsightAgent

GoldRateInsightAgent is a command-line assistant for exploring the LiveChennai daily gold-rate history stored in the project CSV. It uses Gemini function calling to look up rates, calculate summaries, compare periods, and provide the current local date.

## Requirements

- Python 3.10 or later
- A Google Gemini API key with access to the configured model
- Internet access when the agent needs to retrieve missing historical rates

## Project files

```text
GoldRateInsightAgent/
├── gold_rate_agent.py
├── requirements.txt
├── .env.example
└── outputs/
    └── livechennai_gold_rates_2017_2026.csv
```

The CSV columns are `date`, `pure_gold_24k`, and `standard_gold_22k`. Dates use `YYYY-MM-DD`. Both rate columns represent INR per gram.

## Installation

Open PowerShell in the project folder and install the dependencies:

```powershell
python -m pip install -r requirements.txt
```

Create your local environment file:

```powershell
Copy-Item .env.example .env
```

Edit `.env` and set your key:

```env
GEMINI_API_KEY=your_gemini_api_key
GEMINI_MODEL=gemini-3.5-flash-lite
```

Keep `.env` private. The application also accepts `GOOGLE_API_KEY` when `GEMINI_API_KEY` is not set. `GEMINI_MODEL` is optional and defaults to `gemini-3.5-flash-lite`.

## Run the agent

```powershell
python gold_rate_agent.py
```

Enter one question per line. Type `exit` or `quit` to stop.

Example prompts:

```text
What was the 24K gold rate on 2024-05-10?
Summarize 22K rates from 2022-01-01 through 2022-12-31.
Compare average 24K rates before and after 2020-01-01 between 2019-01-01 and 2021-01-01.
What is today's date?
```

The program prints an LLM interaction count, logs tool calls and their results, and labels the final answer with `LLM response:`.

## Available agent tools

- `get_gold_rates` reads daily CSV rows for an inclusive date range. It accepts optional `start_date`, `end_date`, and `limit` arguments.
- `summarize_gold_rates` calculates count, minimum, maximum, and average for a date range. Choose `pure_gold_24k` or `standard_gold_22k` with `purity`.
- `compare_periods` compares summaries on either side of a split date.
- `get_today_date` returns the computer's local date in ISO format.

All reported gold prices are INR per gram.

## Missing data refresh

When a lookup or summary needs dates absent from the CSV, the agent checks the relevant months and fetches missing month tables from LiveChennai. The fetched rows are merged by date, sorted, and saved back to `outputs/livechennai_gold_rates_2017_2026.csv`.

The refresh check does not expect future dates. Its date range is capped at the computer's local date, so dates later in the current month do not trigger a fetch. The LiveChennai rates page is server-rendered HTML, so `requests` retrieves the page and `beautifulsoup4` reads the table.

## Gemini unavailable retry behavior

For Gemini `503 UNAVAILABLE` responses, the application waits 30 seconds and retries up to three times. After the last failed retry, it logs the error and returns a failure message. Other Gemini server errors are not retried.

## Troubleshooting

- **Missing API key**: confirm `.env` is in the project folder and contains `GEMINI_API_KEY=...`.
- **Missing Python packages**: run `python -m pip install -r requirements.txt` in the same environment used to run the agent.
- **CSV not found**: confirm `outputs/livechennai_gold_rates_2017_2026.csv` exists relative to `gold_rate_agent.py`.
- **Gemini model error**: check that your API key has access to the configured model, or set a model available to your account in `.env`.
- **LiveChennai fetch error**: check internet connectivity and try again later. Historical CSV data already present remains available.

## Data note

Rates come from LiveChennai and are reproduced as displayed by that site. The site includes a disclaimer that it does not guarantee rate accuracy or completeness.

## Example session

```text
PS D:\Musavvir\Learning\School-AI\Assignments\S3\GoldRateInsightAgent> python gold_rate_agent.py
Gold-rate agent ready. Model: gemini-3.5-flash-lite. Type 'exit' to quit.
what is gold price today
LLM interaction count: 1
2026-12-25 20:16:55,584 INFO HTTP Request: POST https://generativelanguage.googleapis.com/v1/models/gemini-3.5-flash-lite:generateContent "HTTP/1.1 200 OK"
2026-12-25 20:16:55,799 INFO LLM called tool : get_today_date with arguments {}
2026-12-25 20:16:55,802 INFO Tool get_today_date response to LLM: {'today': '2026-12-25'}
LLM interaction count: 2
2026-12-25 20:16:59,550 INFO HTTP Request: POST https://generativelanguage.googleapis.com/v1/models/gemini-3.5-flash-lite:generateContent "HTTP/1.1 200 OK"
2026-12-25 20:16:59,561 INFO LLM called tool : get_gold_rates with arguments {'limit': 1, 'end_date': '2026-12-25', 'start_date': '2026-12-25'}
2026-12-25 20:16:59,564 INFO Tool get_gold_rates response to LLM: {'count': 1, 'rows': [{'date': '2026-12-25', 'pure_gold_24k': '12725.00', 'standard_gold_22k': '11665.00'}]}
LLM interaction count: 3
2026-12-25 20:17:01,993 INFO HTTP Request: POST https://generativelanguage.googleapis.com/v1/models/gemini-3.5-flash-lite:generateContent "HTTP/1.1 200 OK"
LLM response: On 2026-12-25, the gold prices in INR per gram are:
- **24k Pure Gold:** ₹12,725.00 per gram
- **22k Standard Gold:** ₹11,665.00 per gram
```
