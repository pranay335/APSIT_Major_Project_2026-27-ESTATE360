import os
import asyncio
from dotenv import load_dotenv
load_dotenv(".env")

from langsmith import Client

client = Client()

def get_recent_voice_traces():
    # Fetch recent traces for the Estate360 project
    print("Fetching traces from LangSmith...")
    traces = list(client.list_traces(
        project_name=os.environ.get("LANGCHAIN_PROJECT", "Estate360"),
        limit=5,
    ))
    
    if not traces:
        print("No traces found yet! Make a phone call or use the chat sandbox first.")
        return
        
    for trace in traces:
        print(f"\n[{trace.name}] ID: {trace.id}")
        print(f"Latency: {trace.latency}s | Tokens: {trace.total_tokens}")
        print(f"URL: {trace.url}")

if __name__ == '__main__':
    get_recent_voice_traces()
