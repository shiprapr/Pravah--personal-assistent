"""Time a tiny Gemini call outside Pravah, to see if the key, model or network is slow.

Run from the project folder:  uv run python test_gemini.py
"""

import os
import time

from dotenv import load_dotenv
from google import genai
from google.genai import types

load_dotenv(".env.local")
client = genai.Client(api_key=os.environ["GOOGLE_API_KEY"])

for model in ["gemini-3.8-flash", "gemini-3.5-flash", "gemini-2.5-flash"]:
    for level in [None, "MINIMAL"]:
        config = (
            types.GenerateContentConfig(
                thinking_config=types.ThinkingConfig(thinking_level=level)
            )
            if level
            else None
        )
        start = time.time()
        try:
            r = client.models.generate_content(
                model=model, contents="Say hi in three words.", config=config
            )
            print(
                f"{model:20} thinking={level or 'default':8} {time.time() - start:5.2f}s  {r.text!r}"
            )
        except Exception as e:
            print(
                f"{model:20} thinking={level or 'default':8} ERROR {type(e).__name__}: {str(e)[:150]}"
            )
