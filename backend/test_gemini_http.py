import os
import requests
import json
from dotenv import load_dotenv

load_dotenv()
api_key = os.environ.get("GEMINI_API_KEY")

if not api_key:
    print("NO KEY")
    exit(1)

url = f"https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash:generateContent?key={api_key}"

payload = {
    "contents": [{"parts": [{"text": "Say hello in JSON."}]}],
    "generationConfig": {"temperature": 0.2, "responseMimeType": "application/json"}
}

print("Initiating raw request to Google API...")
try:
    # Use a generous 20s timeout for the raw test
    res = requests.post(url, json=payload, headers={'Content-Type': 'application/json'}, timeout=20.0)
    print(f"Status Code: {res.status_code}")
    if res.status_code == 200:
        print("Raw Success!")
        print(json.dumps(res.json(), indent=2))
    else:
        print(f"API Error: {res.text}")
except Exception as e:
    print(f"Socket/Network Exception: {e}")
