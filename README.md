# Amplenote Chat

A Chainlit-based chat UI for querying your Amplenote notes with AI. Routes questions to either general chat (OpenAI) or note-specific chat (with your Amplenote notes as context).

## Architecture

```
User ─► Chainlit UI (port 8000) ─► amplenote-api-wrapper (port 8001) ─► AmpleNote MCP Server ─► Amplenote API
```

## Prerequisites

- Python 3.11+
- The **amplenote-api-wrapper** must be running on port 8001
- An OpenAI API key (optional for question routing, required for chat via the wrapper)

## Setup

1. Create and activate a virtual environment:
```bash
python3 -m venv venv
source venv/bin/activate
```

2. Install dependencies:
```bash
pip install -r requirements.txt
```

3. Copy and configure environment variables:
```bash
cp .env.example .env
# Edit .env with your settings
```

4. Start the chat server:
```bash
chainlit run app.py --port 8000
```

Or use the provided script:
```bash
bash run_command.sh
```

## Features

- **Smart routing** — LLM-based classification determines if your question is about your notes or general knowledge (falls back to keyword matching if no OpenAI key is set)
- **Note context** — Automatically fetches your recent Amplenote notes and includes them as context
- **Time ranges** — Mention "last 7 days" to narrow note context
- **Graceful fallback** — If Amplenote auth is needed, falls back to general chat
