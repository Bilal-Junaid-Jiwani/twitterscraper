import os
import requests
from dotenv import load_dotenv
from colorama import Fore, init

init(autoreset=True)
load_dotenv()

def debug_api():
    print(f"{Fore.CYAN}--- Gemini API Debugger ---")
    
    keys_str = os.getenv("GEMINI_API_KEY") or os.getenv("GEMINI_API_KEYS")
    if not keys_str:
        print(f"{Fore.RED}❌ No API Keys found in .env")
        return

    keys = [k.strip() for k in keys_str.split(",") if k.strip()]
    print(f"{Fore.MAGENTA}🔑 Found {len(keys)} Keys.")

    # Models to test (from Reddit system inspiration)
    CANDIDATES = [
        "gemini-2.0-flash",
        "gemini-2.0-flash-exp",
        "gemini-1.5-flash",
        "gemini-1.5-pro"
    ]

    payload = {"contents": [{"parts": [{"text": "Hello"}]}]}
    headers = {"Content-Type": "application/json"}

    for i, key in enumerate(keys):
        masked = f"...{key[-6:]}" if len(key) > 6 else "Invalid"
        print(f"\n🔑 Key {i+1}: {masked}")
        
        for model in CANDIDATES:
            print(f"   👉 Testing {model}...", end=" ")
            try:
                url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={key}"
                response = requests.post(url, headers=headers, json=payload, timeout=5)
                
                if response.status_code == 200:
                    print(f"{Fore.GREEN}✅ OK")
                elif response.status_code == 429:
                    print(f"{Fore.YELLOW}⚠️ 429 (Rate Limit)")
                elif response.status_code == 404:
                    print(f"{Fore.RED}❌ 404 (Not Found)")
                else:
                    print(f"{Fore.RED}❌ {response.status_code}")
                    
            except Exception as e:
                print(f"{Fore.RED}Error: {e}")
            
            # Small delay between models
            import time
            time.sleep(0.5)

if __name__ == "__main__":
    debug_api()
