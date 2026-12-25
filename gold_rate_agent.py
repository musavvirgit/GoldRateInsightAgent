"""Command-line Gemini agent for the LiveChennai 10-year gold-rate CSV."""

import csv
import json
import logging
import os
import sys
import calendar
import time
from datetime import date
from pathlib import Path
from pdb import set_trace

from dotenv import load_dotenv
from google import genai
from google.genai import types
import requests
from bs4 import BeautifulSoup

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
logger = logging.getLogger("gold_rate_agent")

ROOT = Path(__file__).resolve().parent
CSV_PATH = ROOT / "outputs" / "livechennai_gold_rates_2017_2026.csv"
MODEL = os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite")


def load_rates():
    with CSV_PATH.open(newline="", encoding="utf-8") as handle:
        return list(csv.DictReader(handle))


RATES = load_rates() if CSV_PATH.exists() else []


def save_rates(rows):
    rows.sort(key=lambda row: row["date"])
    with CSV_PATH.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=["date", "pure_gold_24k", "standard_gold_22k"])
        writer.writeheader()
        writer.writerows(rows)


def fetch_month(year, month):
    """Fetch a month's server-rendered rate table from LiveChennai."""
    url = f"https://www.livechennai.com/get_goldrate_history.asp?monthno={month}&yearno={year}"
    headers = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/159.0.0.0 Safari/537.36",
               "Referer": "https://www.livechennai.com/"}
    response = requests.get(url, headers=headers, timeout=30)
    response.raise_for_status()
    soup = BeautifulSoup(response.text, "html.parser")
    fetched = []
    for row in soup.select("table tr"):
        cells = [cell.get_text(" ", strip=True) for cell in row.select("td, th")]
        if len(cells) >= 3 and cells[0][:2].isdigit() and "/" in cells[0]:
            fetched.append({"date": f"{year}-{month:02d}-{int(cells[0][:2]):02d}",
                            "pure_gold_24k": cells[1], "standard_gold_22k": cells[2]})
    return fetched


def ensure_range_available(start_date=None, end_date=None):
    """Fetch requested month pages that contain dates absent from the local CSV."""
    first = date.fromisoformat(start_date) if start_date else date.fromisoformat(RATES[0]["date"]) if RATES else date.today()
    requested_last = date.fromisoformat(end_date) if end_date else date.today()
    last = min(requested_last, date.today())
    if first > last:
        return
    existing = {row["date"] for row in RATES}
    missing_months = []
    for year in range(first.year, last.year + 1):
        for month in range(1, 13):
            month_start = date(year, month, 1)
            month_end = date(year, month, calendar.monthrange(year, month)[1])
            if month_end < first or month_start > last:
                continue
            expected_days = [date(year, month, day).isoformat()
                             for day in range(1, calendar.monthrange(year, month)[1] + 1)
                             if first <= date(year, month, day) <= last]
            if any(day not in existing for day in expected_days):
                missing_months.append((year, month))
    if not missing_months:
        return
    logger.info("Fetching %d missing month(s) from LiveChennai", len(missing_months))
    merged = {row["date"]: row for row in RATES}
    for year, month in missing_months:
        logger.info("Fetching LiveChennai rates for %04d-%02d", year, month)
        for row in fetch_month(year, month):
            merged[row["date"]] = row
    RATES[:] = sorted(merged.values(), key=lambda row: row["date"])
    save_rates(RATES)
    logger.info("Updated CSV with %d total daily rows", len(RATES))


def filter_rows(start_date=None, end_date=None):
    rows = RATES
    if start_date:
        rows = [r for r in rows if r["date"] >= start_date]
    if end_date:
        rows = [r for r in rows if r["date"] <= end_date]
    return rows


def get_gold_rates(start_date=None, end_date=None, limit=100):
    """Return daily INR-per-gram rates in an inclusive ISO-date range."""
    ensure_range_available(start_date, end_date)
    rows = filter_rows(start_date, end_date)
    return {"count": len(rows), "rows": rows[: max(1, min(int(limit), 1000))]}


def summarize_gold_rates(start_date=None, end_date=None, purity="pure_gold_24k"):
    """Return statistics for INR-per-gram rates in a date range."""
    ensure_range_available(start_date, end_date)
    if purity not in {"pure_gold_24k", "standard_gold_22k"}:
        raise ValueError("purity must be pure_gold_24k or standard_gold_22k")
    rows = filter_rows(start_date, end_date)
    values = [float(r[purity]) for r in rows]
    if not values:
        return {"count": 0}
    return {"count": len(values), "min": min(values), "max": max(values),
            "average": round(sum(values) / len(values), 2),
            "first": rows[0], "last": rows[-1], "purity": purity}


def compare_periods(start_date, split_date, end_date, purity="pure_gold_24k"):
    """Compare averages before and after an ISO split date."""
    left = summarize_gold_rates(start_date, split_date, purity)
    right = summarize_gold_rates(split_date, end_date, purity)
    return {"before_or_at_split": left, "from_split_onward": right}


def get_today_date():
    """Return the local machine date in ISO format."""
    return {"today": date.today().isoformat()}


def generate_content_with_retry(client, contents):
    """Retry Gemini 503 unavailable errors up to three times, waiting 30 seconds."""
    for retry_number in range(4):
        try:
            return client.models.generate_content(model=MODEL, contents=contents,
                config=types.GenerateContentConfig(system_instruction=(
                    "You answer questions using the supplied gold-rate tools. The CSV rates are per gram in Indian rupees (INR). "
                    "Always state that prices are INR per gram when reporting them. Dates are ISO format. "
                    "Use tools for factual CSV questions and keep answers concise."), tools=[TOOL]))
        except genai.errors.ServerError as exc:
            if getattr(exc, "status_code", None) != 503:
                raise
            if retry_number == 3:
                logger.error("Gemini remained unavailable after 3 retries: %s", exc)
                raise
            logger.warning("Gemini returned 503 UNAVAILABLE. Retry %d of 3 in 30 seconds.", retry_number + 1)
            time.sleep(30)


FUNCTIONS = {"get_gold_rates": get_gold_rates, "summarize_gold_rates": summarize_gold_rates,
             "compare_periods": compare_periods, "get_today_date": get_today_date}

TOOL = types.Tool(function_declarations=[
    types.FunctionDeclaration(name="get_gold_rates", description="Read daily gold prices from the CSV. Both price columns are INR per gram.",
                              parameters=types.Schema(type="OBJECT", properties={
                                  "start_date": types.Schema(type="STRING"), "end_date": types.Schema(type="STRING"),
                                  "limit": types.Schema(type="INTEGER")})),
    types.FunctionDeclaration(name="summarize_gold_rates", description="Calculate statistics for gold prices in INR per gram for a date range.",
                              parameters=types.Schema(type="OBJECT", properties={
                                  "start_date": types.Schema(type="STRING"), "end_date": types.Schema(type="STRING"),
                                  "purity": types.Schema(type="STRING")})),
    types.FunctionDeclaration(name="compare_periods", description="Compare averages around a split date.",
                              parameters=types.Schema(type="OBJECT", properties={
                                  "start_date": types.Schema(type="STRING"), "split_date": types.Schema(type="STRING"),
                                  "end_date": types.Schema(type="STRING"), "purity": types.Schema(type="STRING")})),
    types.FunctionDeclaration(name="get_today_date", description="Get today's local date as YYYY-MM-DD.",
                              parameters=types.Schema(type="OBJECT", properties={})),
])


def answer(client, prompt):
    contents = [types.Content(role="user", parts=[types.Part(text=prompt)])]
    interaction_count = 0
    for _ in range(8):
        interaction_count += 1
        print(f"LLM interaction count: {interaction_count}", flush=True)
        try:
            response = generate_content_with_retry(client, contents)
        except genai.errors.ServerError as exc:
            return f"Gemini request failed after 3 retries: {exc}"
        parts = response.candidates[0].content.parts
        calls = [p.function_call for p in parts if p.function_call]
        if not calls:
            return response.text
        contents.append(response.candidates[0].content)
        for call in calls:
            try:
                arguments = dict(call.args)
                logger.info("LLM called tool : %s with arguments %s", call.name, arguments)
                result = FUNCTIONS[call.name](**arguments)
                logger.info("Tool %s response to LLM: %s", call.name, result)
            except Exception as exc:
                result = {"error": str(exc)}
                logger.info("Tool %s response to LLM: %s", call.name, result)
            contents.append(types.Content(role="user", parts=[types.Part(
                function_response=types.FunctionResponse(name=call.name, response=result))]))
    return "I could not complete that request."


def main():
    load_dotenv(ROOT / ".env")
    key = os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY")
    if not key:
        raise SystemExit("Set GEMINI_API_KEY in .env")
    if not CSV_PATH.exists():
        raise SystemExit(f"CSV not found: {CSV_PATH}")
    client = genai.Client(api_key=key)
    print(f"Gold-rate agent ready. Model: {MODEL}. Type 'exit' to quit.")
    for line in sys.stdin:
        prompt = line.strip()
        if prompt.lower() in {"exit", "quit"}:
            break
        if prompt:
            response_text = answer(client, prompt)
            print(f"LLM response: {response_text}", flush=True)


if __name__ == "__main__":
    main()




