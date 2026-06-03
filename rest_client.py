import requests
import json
import random
import time
from colorama import Fore, init
import os
from dotenv import load_dotenv

init(autoreset=True)

class GeminiREST:
    def __init__(self, api_keys):
        self.api_keys = [k.strip() for k in api_keys if k.strip()]
        self.current_index = 0
        self.base_url = "https://generativelanguage.googleapis.com/v1beta/models"

    def get_next_key(self):
        key = self.api_keys[self.current_index]
        self.current_index = (self.current_index + 1) % len(self.api_keys)
        return key

    def list_models(self):
        """List all available models for the first key"""
        if not self.api_keys: return []
        key = self.api_keys[0]
        url = f"{self.base_url}?key={key}"
        try:
            resp = requests.get(url, timeout=10)
            if resp.status_code == 200:
                models = resp.json().get('models', [])
                # Filter for models that support generateContent
                return [m['name'].replace('models/', '') for m in models if 'generateContent' in m.get('supportedGenerationMethods', [])]
            else:
                print(f"{Fore.RED}List Models Failed: {resp.status_code} - {resp.text}")
                return []
        except Exception as e:
            print(f"{Fore.RED}List Models Error: {e}")
            return []

    def generate_content(self, model_name, prompt):
        # Retry across all keys
        for attempt in range(len(self.api_keys)):
            key = self.get_next_key()
            url = f"{self.base_url}/{model_name}:generateContent?key={key}"
            
            headers = {"Content-Type": "application/json"}
            data = {
                "contents": [{"parts": [{"text": prompt}]}],
                "generationConfig": {"response_mime_type": "application/json"}
            }

            try:
                response = requests.post(url, headers=headers, json=data, timeout=10)
                
                if response.status_code == 200:
                    return response.json()
                elif response.status_code == 429:
                    print(f"{Fore.YELLOW}Key ...{key[-4:]} Rate Limited (429). Rotating...")
                    time.sleep(1) # Short cool-off
                    continue
                else:
                    print(f"{Fore.RED}Error Key ...{key[-4:]}: {response.status_code} - {response.text[:100]}")
                    continue
                    
            except Exception as e:
                print(f"{Fore.RED}Request Failed: {e}")
                continue
        
        return None

if __name__ == "__main__":
    load_dotenv()
    
    keys_str = os.getenv("GEMINI_API_KEYS") or os.getenv("GEMINI_API_KEY", "")
    keys = keys_str.split(",")
    
    if not keys or not keys[0].strip():
        print("No keys found in .env (GEMINI_API_KEYS or GEMINI_API_KEY)")
        exit()
        
    client = GeminiREST(keys)
    
    print(f"{Fore.CYAN}--- Listing Available Models ---")
    available_models = client.list_models()
    
    if available_models:
        print(f"{Fore.GREEN}✅ Found Models: {available_models}")
        target_models = available_models
    else:
        print(f"{Fore.RED}❌ No models found or list failed. Trying defaults.")
        target_models = ["gemini-1.5-flash", "gemini-pro"]
        
    print(f"\n{Fore.CYAN}--- Testing Generation ---")
    for m in target_models:
        print(f"Testing {m}...", end=" ")
        res = client.generate_content(m, "Say hi")
        if res and "candidates" in str(res):
            print(f"{Fore.GREEN}SUCCESS! 🚀")
            break
        else:
            print(f"{Fore.RED}FAILED")
