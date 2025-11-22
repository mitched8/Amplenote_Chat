import os
import json
import requests
import chainlit as cl
from openai import AsyncOpenAI
from dotenv import load_dotenv

# Load environment variables from .env file
load_dotenv()

# Initialize OpenAI client
# Ensure OPENAI_API_KEY is set in your environment variables
client = AsyncOpenAI(api_key=os.environ.get("OPENAI_API_KEY"))

NOTES_API_URL = "http://localhost:8000/api/notes?days=30"

@cl.on_chat_start
async def start():
    """
    Called when the chat session starts.
    Fetches notes from the local API and stores them in the user session.
    """
    msg = cl.Message(content="Connecting to your notes API...")
    await msg.send()

    try:
        response = requests.get(NOTES_API_URL)
        response.raise_for_status()
        data = response.json()
        
        notes = data.get("notes", [])
        count = data.get("count", 0)
        
        # specific formatting for context
        context_parts = []
        for note in notes:
            title = note.get("name", "Untitled")
            tags = ", ".join(note.get("tags", []))
            # Assuming 'content' or 'text' field exists based on the goal to summarize.
            # Fallback to empty string if not found to avoid crashing.
            content = note.get("content", note.get("text", "")) 
            
            context_parts.append(f"Title: {title}\nTags: {tags}\nContent:\n{content}\n---\n")
            
        notes_context = "\n".join(context_parts)
        
        # Store in session
        cl.user_session.set("notes_context", notes_context)
        print(f"Context loaded, length: {len(notes_context)}")
        
        msg.content = f"Successfully loaded {count} notes! You can now ask questions about them."
        await msg.update()
        
    except requests.exceptions.ConnectionError:
        msg.content = "⚠️ Could not connect to the local notes API at http://localhost:8000.\nPlease ensure your local API wrapper is running."
        await msg.update()
    except Exception as e:
        msg.content = f"⚠️ An error occurred while fetching notes: {str(e)}"
        await msg.update()

@cl.on_message
async def main(message: cl.Message):
    """
    Called when a user sends a message.
    Generates a response using OpenAI based on the stored notes context.
    """
    notes_context = cl.user_session.get("notes_context")
    
    if not notes_context:
        await cl.Message(content="I don't have access to your notes. Please make sure the API is running and restart the chat.").send()
        return

    system_prompt = (
        "You are a helpful assistant. Use the provided context to answer questions about the user's notes. "
        "Cite the note title when using information from a specific note. "
        "If the answer is not in the context, say you don't know based on the available notes."
    )
    
    # Construct messages for the LLM
    messages = [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": f"Context:\n{notes_context}\n\nUser Question: {message.content}"}
    ]

    msg = cl.Message(content="")
    await msg.send()

    print("Sending request to OpenAI...")
    try:
        stream = await client.chat.completions.create(
            model="gpt-3.5-turbo", # Or gpt-4 if preferred
            messages=messages,
            stream=True,
        )

        print("Stream started...")
        async for part in stream:
            if token := part.choices[0].delta.content:
                await msg.stream_token(token)
        
        print("Stream finished.")
        await msg.update()
        
    except Exception as e:
        print(f"Error: {e}")
        msg.content = f"⚠️ Error generating response: {str(e)}"
        await msg.update()

