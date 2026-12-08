
"""StepFun public web search for GuideBot.

Search retrieves public information.
The LLM is responsible for understanding the user's question,
deciding what to search for, and producing a concise answer.
Credentials never enter tool output or logs.
"""

from datetime import datetime, timezone

import requests


# ---------------------------------------------------------------------
# Tool definition
# ---------------------------------------------------------------------

TOOL = {
    "type": "function",
    "function": {
        "name": "web_search",
        "description": (
            "查询互联网公开资料。"
            "当问题需要实时信息、最新动态或外部资料时使用。"
            "根据搜索结果回答用户的问题，保持回答简洁、准确。"
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "query": {
                    "type": "string",
                    "description": "搜索关键词，应围绕用户实际问题组织。",
                }
            },
            "required": ["query"],
        },
    },
}


# ---------------------------------------------------------------------
# Search implementation
# ---------------------------------------------------------------------

SEARCH_URL = "https://api.stepfun.com/v1/search"
SEARCH_RESULT_COUNT = 3
SEARCH_TIMEOUT = 20

MAX_QUERY_LENGTH = 1000
MAX_SNIPPET_LENGTH = 2000
MAX_CONTENT_LENGTH = 4000


def search(secret: str, query: str) -> dict:
    """Search public web pages using the StepFun search API."""

    if not isinstance(query, str) or not query.strip():
        return {
            "ok": False,
            "error": "invalid_search_query",
        }

    query = query.strip()

    if len(query) > MAX_QUERY_LENGTH:
        return {
            "ok": False,
            "error": "invalid_search_query",
        }

    if not isinstance(secret, str) or not secret.strip():
        return {
            "ok": False,
            "error": "missing_api_credentials",
        }

    try:
        response = requests.post(
            SEARCH_URL,
            headers={
                "Authorization": "Bearer " + secret,
            },
            json={
                "query": query,
                "n": SEARCH_RESULT_COUNT,
            },
            timeout=SEARCH_TIMEOUT,
        )

        if response.status_code != 200:
            return {
                "ok": False,
                "error": "search_http_" + str(response.status_code),
            }

        try:
            data = response.json()
        except ValueError:
            return {
                "ok": False,
                "error": "invalid_search_response",
            }

        if not isinstance(data, dict):
            return {
                "ok": False,
                "error": "invalid_search_response",
            }

        raw_results = data.get("results", [])

        if not isinstance(raw_results, list):
            return {
                "ok": False,
                "error": "invalid_search_response",
            }

        results = []

        for item in raw_results[:SEARCH_RESULT_COUNT]:
            if not isinstance(item, dict):
                continue

            results.append({
                "url": item.get("url", ""),
                "title": item.get("title", ""),
                "time": item.get("time", ""),
                "snippet": str(
                    item.get("snippet", "")
                )[:MAX_SNIPPET_LENGTH],
                "content": str(
                    item.get("content", "")
                )[:MAX_CONTENT_LENGTH],
            })

        return {
            "ok": True,
            "query": query,
            "searched_at_utc": datetime.now(
                timezone.utc
            ).isoformat(),
            "note": (
                "如果搜索结果不足以确认答案，应明确说明。"
            ),
            "results": results,
        }

    except requests.Timeout:
        return {
            "ok": False,
            "error": "search_timeout",
        }

    except requests.RequestException:
        return {
            "ok": False,
            "error": "search_request_failed",
        }
