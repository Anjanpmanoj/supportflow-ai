"""Run by hand to check your Gemini key and model:  python check_gemini.py

(Not a pytest test: it makes one real API call, so it is kept out of the
automated test run.)
"""

import os
from dotenv import load_dotenv
from google import genai

load_dotenv()

api_key = os.getenv("GEMINI_API_KEY")

if not api_key:
    raise ValueError("GEMINI_API_KEY was not found in your .env file.")

client = genai.Client(api_key=api_key)

response = client.models.generate_content(
    model=os.getenv("GEMINI_MODEL", "gemini-3.8-flash"),
    contents="Write a short, polite customer support reply acknowledging a delayed order."
)

print(response.text)
