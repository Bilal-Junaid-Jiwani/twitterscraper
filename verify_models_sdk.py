from google import genai
import os
from dotenv import load_dotenv

load_dotenv()
api_key = os.getenv("GEMINI_API_KEY") or os.getenv("GEMINI_API_KEYS", "").split(",")[0]

if not api_key:
    print("❌ API Key not found!")
    exit()

print(f"🔑 Using API Key: ...{api_key[-4:]}")

try:
    client = genai.Client(api_key=api_key)

    print("\n--- Available Models ---")
    try:
        # List all models
        pager = client.models.list() 
        # Use a loop as it might be a pager object
        count = 0
        for model in pager:
            print(f"✅ Found: {model.name}")
            count += 1
            if count >= 20: break 
        
        if count == 0:
            print("⚠️ No models found in list.")
            
    except Exception as e:
        print(f"❌ Error listing models: {e}")

    print("\n--- Test Generation ---")
    # Try a list of potential new models
    test_models = ["gemini-2.0-flash", "gemini-2.0-flash-exp", "gemini-1.5-flash", "gemini-1.5-pro"]

    for m in test_models:
        print(f"Testing {m}...", end=" ")
        try:
            client.models.generate_content(model=m, contents="Hi")
            print("SUCCESS! 🚀")
        except Exception as e:
            print(f"Failed: {str(e)[:100]}")

except Exception as e:
    print(f"❌ SDK Client Error: {e}\nTry running: pip install google-genai")
