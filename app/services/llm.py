import os
import requests
import json
from dotenv import load_dotenv
from app.core.logging import get_logger

load_dotenv()

HF_TOKEN = os.getenv("GROQ_API_KEY")

API_URL = "https://api.groq.com/openai/v1/chat/completions"

headers = {
    "Authorization": f"Bearer {HF_TOKEN}",
    "Content-Type": "application/json"
}

logger = get_logger(__name__)

def generate_answer(prompt):
    payload = {
        "model": "openai/gpt-oss-20b",
        "messages": [
            {
                "role": "user",
                "content": prompt
            }
        ],
        "max_tokens": 200,
        "temperature": 0.5
    }
    response = requests.post(
        API_URL,
        headers=headers,
        json=payload
    )

    logger.info("LLM response received: status_code=%s", response.status_code)
    print(response.status_code)
    if response.status_code != 200:
        logger.error("LLM request failed: status_code=%s", response.status_code)
        return "LLM Error"

    result = response.json()

    answer = result["choices"][0]["message"]["content"]

    return answer


# NEW — streaming version
def generate_answer_stream(prompt: str):
    """
    Generator function — yields one token at a time.
    HuggingFace router supports OpenAI-compatible SSE streaming.
    """
    payload = {
        "model": "openai/gpt-oss-20b",
        "messages": [{"role": "user", "content": prompt}],
        "max_tokens": 100,
        "temperature": 0.5,
        "stream": True   # this is the only change in payload
    }

    response = requests.post(
        API_URL,
        headers=headers,
        json=payload,
        stream=True      # tell requests to not download all at once
    )

    if response.status_code != 200:
        logger.error("LLM streaming request failed: status_code=%s", response.status_code)
        yield "LLM Error"
        return

    logger.info("LLM streaming response started: status_code=%s", response.status_code)

    # HuggingFace returns SSE lines like:
    # data: {"choices": [{"delta": {"content": "Hello"}}]}
    # data: [DONE]
    # iter_lines() waits until a complete line arrives from the server, then yields it.
    for line in response.iter_lines():
        if not line:
            continue

        # decode bytes to string
        line = line.decode("utf-8")

        # skip empty or non-data lines
        if not line.startswith("data:"):
            continue

        # remove "data: " prefix
        data_str = line[len("data:"):].strip()

        # stream is done
        if data_str == "[DONE]":
            break

        try:
            data = json.loads(data_str)
            if not data.get("choices"):
                continue

            token = data["choices"][0]["delta"].get("content", "")
            if token:
                yield token
        except (json.JSONDecodeError, KeyError):
            logger.warning("Received an invalid LLM streaming event")
            continue
