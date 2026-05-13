"""
Idea 5: PDF → text → Claude headless CLI → structured metrics.
Uses claude CLI subprocess (same pattern as autorss-feed editor backend).
No paid API — requires claude CLI on PATH.
"""
import json
import logging
import os
import re
import subprocess
import tempfile
from pathlib import Path

import pdfplumber

logger = logging.getLogger(__name__)

SCHEMA = {
    "ticker": "string",
    "period": "string (e.g. '2024-Q1', '2023-FY')",
    "revenue": "number in millions RUB, null if not found",
    "ebitda": "number in millions RUB, null if not found",
    "net_profit": "number in millions RUB, null if not found",
    "ebitda_yoy_pct": "YoY% change in EBITDA, null if not found",
    "revenue_yoy_pct": "YoY% change in revenue, null if not found",
}

PROMPT_TEMPLATE = """Extract financial metrics from this report excerpt. Respond ONLY with valid JSON matching this schema:
{schema}

Ticker context: {ticker}

Report text:
{text}

JSON:"""


def extract_text_from_pdf(pdf_bytes: bytes) -> str:
    with tempfile.NamedTemporaryFile(suffix=".pdf", delete=False) as f:
        f.write(pdf_bytes)
        tmp_path = f.name
    try:
        text_parts = []
        with pdfplumber.open(tmp_path) as pdf:
            for page in pdf.pages[:15]:  # first 15 pages
                t = page.extract_text()
                if t:
                    text_parts.append(t)
        return "\n".join(text_parts)[:8000]
    finally:
        Path(tmp_path).unlink(missing_ok=True)


def _call_claude(prompt: str) -> str:
    claude_path = os.environ.get("CLAUDE_PATH", "claude")
    try:
        result = subprocess.run(
            [claude_path, "--output-format", "text", "-p", prompt],
            capture_output=True,
            encoding="utf-8",
            timeout=120,
            shell=False,
            creationflags=0x00000200,  # CREATE_NEW_PROCESS_GROUP on Windows
        )
        return result.stdout.strip()
    except Exception as e:
        logger.warning("claude subprocess failed: %s", e)
        return ""


def _parse_json_response(text: str) -> dict | None:
    # try direct parse
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        pass
    # try extract from markdown code block
    m = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", text, re.DOTALL)
    if m:
        try:
            return json.loads(m.group(1))
        except json.JSONDecodeError:
            pass
    # try first { ... }
    m = re.search(r"\{.*\}", text, re.DOTALL)
    if m:
        try:
            return json.loads(m.group())
        except json.JSONDecodeError:
            pass
    return None


def extract_metrics(pdf_bytes: bytes, ticker: str) -> dict | None:
    """
    Extract financial metrics from PDF bytes.
    Returns dict matching SCHEMA or None on failure.
    """
    text = extract_text_from_pdf(pdf_bytes)
    if not text.strip():
        logger.warning("no text extracted from PDF for %s", ticker)
        return None

    prompt = PROMPT_TEMPLATE.format(
        schema=json.dumps(SCHEMA, ensure_ascii=False, indent=2),
        ticker=ticker,
        text=text,
    )
    raw = _call_claude(prompt)
    if not raw:
        return None

    metrics = _parse_json_response(raw)
    if metrics is None:
        logger.warning("failed to parse LLM response for %s: %r", ticker, raw[:200])
    return metrics
