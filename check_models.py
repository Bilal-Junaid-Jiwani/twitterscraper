from google import genai
import os
from dotenv import load_dotenv

# Load local .env
load_dotenv()

api_key = os.getenv("GEMINI_API_KEY") or os.getenv("GEMINI_API_KEYS", "").split(",")[0]

CANDIDATES = [
    "gemini-2.0-flash",
    "gemini-2.0-flash-exp",
    "gemini-1.5-flash", 
    "gemini-1.5-flash-latest",
    "gemini-1.5-pro",
    "gemini-pro"
]

if not api_key:
    print("❌ API Key not found!")
else:
    print(f"Testing models with API Key: ...{api_key[-4:]}")
    try:
        client = genai.Client(api_key=api_key)
        
        for model_id in CANDIDATES:
            print(f"\nTrying: {model_id}...", end=" ")
            try:
                response = client.models.generate_content(
                    model=model_id,
                    contents="Say hello"
                )
                print(f"✅ SUCCESS! Response: {response.text[:20]}...")
            except Exception as e:
                print(f"❌ FAILED: {str(e)[:100]}")
    except Exception as e:
        print(f"❌ SDK Client Error: {e}\nTry running: pip install google-genai")
