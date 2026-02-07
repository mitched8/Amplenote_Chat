import os
import re
import json
import logging
import requests
import chainlit as cl
from dotenv import load_dotenv

# Load environment variables from .env file
load_dotenv()

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(name)s] %(levelname)s: %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)
logger = logging.getLogger("amplenote-chat")

# API Wrapper endpoints
# Chainlit runs on port 8000, API wrapper runs on port 8001
API_BASE_URL = os.getenv("API_WRAPPER_URL", "http://localhost:8001")
NOTES_API_URL = f"{API_BASE_URL}/api/notes?days=30"
CHAT_API_URL = f"{API_BASE_URL}/api/chat"
CHAT_WITH_CONTEXT_API_URL = f"{API_BASE_URL}/api/chat-with-context"

# OpenAI client for question classification (optional, falls back to keywords)
OPENAI_API_KEY = os.getenv("OPENAI_API_KEY")


@cl.on_chat_start
async def start():
    """
    Called when the chat session starts.
    Checks API connection and prepares for both general and note-specific questions.
    """
    msg = cl.Message(content="Connecting to API wrapper...")
    await msg.send()

    try:
        response = requests.get(f"{API_BASE_URL}/api/health", timeout=10)
        response.raise_for_status()

        notes_response = requests.get(NOTES_API_URL, timeout=10)
        if notes_response.status_code == 200:
            data = notes_response.json()
            count = data.get("count", 0)
            msg.content = f"Connected! I can answer general questions and questions about your {count} recent notes."
        elif notes_response.status_code == 401:
            msg.content = "API connected but AmpleNote authentication required. I can still answer general questions!"
        else:
            msg.content = "Connected! I can answer general questions. Note access may be limited."

        await msg.update()

    except requests.exceptions.ConnectionError:
        msg.content = (
            f"Could not connect to the API wrapper at {API_BASE_URL}.\n"
            "Please ensure your API wrapper is running.\n\n"
            "To start it, run:\n"
            "cd amplenote-api-wrapper && python3 main.py"
        )
        await msg.update()
    except requests.exceptions.Timeout:
        msg.content = (
            f"API wrapper at {API_BASE_URL} did not respond in time.\n"
            "Please check if it's running and responding."
        )
        await msg.update()
    except Exception as exc:
        msg.content = f"An error occurred: {exc}"
        await msg.update()


# ---------------------------------------------------------------------------
# Question routing — LLM-based with keyword fallback
# ---------------------------------------------------------------------------
NOTE_KEYWORDS = [
    "my note", "my notes", "note about", "notes about",
    "in my notes", "from my notes", "what did i", "what have i",
    "summarize", "summarise", "summary", "summaries",
    "recent notes", "my recent", "latest note", "latest notes",
    "what's in my", "what are my", "tell me about my",
    "amplenote", "ample note",
]


def _keyword_is_note_related(message: str) -> bool:
    """Fallback keyword-based classifier."""
    message_lower = message.lower()
    return any(keyword in message_lower for keyword in NOTE_KEYWORDS)


async def _llm_classify_question(message: str) -> bool:
    """Use a cheap OpenAI call to classify whether the question is about the user's notes."""
    if not OPENAI_API_KEY:
        return _keyword_is_note_related(message)

    try:
        from openai import AsyncOpenAI
        client = AsyncOpenAI(api_key=OPENAI_API_KEY)
        response = await client.chat.completions.create(
            model="gpt-4o-mini",
            messages=[
                {
                    "role": "system",
                    "content": (
                        "You are a classifier. The user will send a message. "
                        "Determine if the message is asking about their personal notes, "
                        "documents, tasks, or Amplenote data — or if it is a general "
                        "knowledge question.\n"
                        "Reply with exactly one word: NOTES or GENERAL."
                    ),
                },
                {"role": "user", "content": message},
            ],
            temperature=0,
            max_tokens=5,
        )
        answer = response.choices[0].message.content.strip().upper()
        return answer == "NOTES"
    except Exception as exc:
        logger.warning("LLM classification failed, falling back to keywords: %s", exc)
        return _keyword_is_note_related(message)


async def is_note_related_question(message: str) -> bool:
    """Determine if a question is about the user's notes."""
    # Fast-path: explicit Amplenote mentions always route to notes
    lower = message.lower()
    if "amplenote" in lower or "ample note" in lower:
        return True

    return await _llm_classify_question(message)


@cl.on_message
async def main(message: cl.Message):
    """
    Called when a user sends a message.
    Routes to appropriate API endpoint based on question type.
    """
    msg = cl.Message(content="")
    await msg.send()

    try:
        is_note_question = await is_note_related_question(message.content)

        if is_note_question:
            logger.info("Routing to chat-with-context: %s", message.content[:80])

            # Extract days from message if specified (e.g., "last 7 days")
            days = 30
            days_match = re.search(r"(\d+)\s*days?", message.content.lower())
            if days_match:
                days = int(days_match.group(1))

            response = requests.post(
                CHAT_WITH_CONTEXT_API_URL,
                json={"message": message.content, "days": days},
                timeout=60,
            )

            if response.status_code == 401:
                await msg.stream_token("AmpleNote authentication required. Answering as general question:\n\n")
                response = requests.post(
                    CHAT_API_URL,
                    json={"message": message.content},
                    timeout=60,
                )
                response.raise_for_status()
                data = response.json()
                await msg.stream_token(data.get("response", "No response"))
            elif response.status_code != 200:
                error_msg = f"API error (status {response.status_code})"
                try:
                    error_data = response.json()
                    error_msg = error_data.get("detail", error_msg)
                except Exception:
                    pass
                await msg.stream_token(f"Error: {error_msg}")
            else:
                data = response.json()
                response_text = data.get("response", "No response")
                for char in response_text:
                    await msg.stream_token(char)
        else:
            logger.info("Routing to general chat: %s", message.content[:80])
            response = requests.post(
                CHAT_API_URL,
                json={"message": message.content},
                timeout=60,
            )
            response.raise_for_status()
            data = response.json()
            response_text = data.get("response", "No response")
            for char in response_text:
                await msg.stream_token(char)

        await msg.update()

    except requests.exceptions.ConnectionError:
        msg.content = f"Could not connect to the API wrapper at {API_BASE_URL}.\nPlease ensure it's running."
        await msg.update()
    except requests.exceptions.Timeout:
        msg.content = f"API wrapper at {API_BASE_URL} timed out. The request may be taking too long."
        await msg.update()
    except requests.exceptions.HTTPError as exc:
        error_detail = "Unknown error"
        try:
            error_data = exc.response.json()
            error_detail = error_data.get("detail", str(exc))
        except Exception:
            error_detail = str(exc)
        msg.content = f"API error: {error_detail}"
        await msg.update()
    except Exception as exc:
        logger.error("Unhandled error: %s", exc)
        msg.content = f"Error generating response: {exc}"
        await msg.update()
