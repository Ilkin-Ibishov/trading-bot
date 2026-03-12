import os
from google import genai
from google.genai import types
from dotenv import load_dotenv

load_dotenv()
print("KEY LOADED:", "YES" if os.environ.get("GEMINI_API_KEY") else "NO")

client = genai.Client()
model = "gemini-2.0-flash"

print(f"Calling {model}...")

try:
    response = client.models.generate_content(
        model=model,
        contents='Say hello in strictly {"hello": "world"} JSON format.',
        config=types.GenerateContentConfig(
            response_mime_type="application/json",
            temperature=0.2
        ),
    )
    print("SUCCESS:")
    print(response.text)
except Exception as e:
    print(f"FAILED: {e}")
