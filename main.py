import asyncio
import sqlite3
import os
import random
import json
import logging
from datetime import datetime, timezone, timedelta
from typing import List, Dict, Optional
import aiohttp
from dotenv import load_dotenv
import nodriver as uc
from selectolax.parser import HTMLParser
from colorama import Fore, Style, init

# Initialize Colorama
init(autoreset=True)

# Load environment variables
load_dotenv()

# Configure logging (Minimal, let colorama handle main output)
logging.basicConfig(level=logging.ERROR, format='%(asctime)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)

class DatabaseManager:
    """
    Manages SQLite database interactions for storing leads and avoiding duplicates.
    """
    def __init__(self, db_path: str = None):
        if db_path is None:
            db_path = os.getenv("DB_FILE", "leads.db")
        self.db_path = db_path
        self._init_db()

    def _init_db(self):
        """Initialize the database schema."""
        try:
            with sqlite3.connect(self.db_path) as conn:
                cursor = conn.cursor()
                cursor.execute("""
                    CREATE TABLE IF NOT EXISTS leads (
                        post_id TEXT PRIMARY KEY,
                        user_handle TEXT,
                        content TEXT,
                        tier TEXT,
                        status TEXT DEFAULT 'New',
                        reason TEXT,
                        sales_hook TEXT,
                        confidence INTEGER,
                        timestamp DATETIME DEFAULT CURRENT_TIMESTAMP
                    )
                """)
                
                # Check if 'status' column exists (migration for existing DBs)
                try:
                    cursor.execute("SELECT status FROM leads LIMIT 1")
                except sqlite3.OperationalError:
                    print(f"{Fore.YELLOW}⚠️ Migrating DB: Adding 'status' column...")
                    cursor.execute("ALTER TABLE leads ADD COLUMN status TEXT DEFAULT 'New'")
                
                conn.commit()
            print(f"{Fore.GREEN}✅ Database initialized at {self.db_path}")
        except Exception as e:
            print(f"{Fore.RED}❌ Failed to initialize database: {e}")

    def lead_exists(self, post_id: str) -> bool:
        """Check if a lead has already been processed."""
        try:
            with sqlite3.connect(self.db_path) as conn:
                cursor = conn.cursor()
                cursor.execute("SELECT 1 FROM leads WHERE post_id = ?", (post_id,))
                return cursor.fetchone() is not None
        except Exception as e:
            print(f"{Fore.RED}DB Error: {e}")
            return False

    def save_lead(self, lead_data: Dict):
        """Save a processed lead to the database."""
        try:
            with sqlite3.connect(self.db_path) as conn:
                cursor = conn.cursor()
                cursor.execute("""
                    INSERT INTO leads (post_id, user_handle, content, tier, reason, sales_hook, confidence)
                    VALUES (?, ?, ?, ?, ?, ?, ?)
                """, (
                    lead_data.get('post_id'),
                    lead_data.get('user_handle'),
                    lead_data.get('content'),
                    lead_data.get('tier'),
                    lead_data.get('reason'),
                    lead_data.get('sales_hook'),
                    lead_data.get('confidence')
                ))
                conn.commit()
            print(f"{Fore.CYAN}💾 Saved lead {lead_data.get('post_id')} ({lead_data.get('tier')})")
        except sqlite3.IntegrityError:
            pass # Already exists
        except Exception as e:
            print(f"{Fore.RED}Error saving lead: {e}")

class GeminiREST:
    """
    Direct REST API client for Gemini 2.0 Flash in 'Ghost Mode'.
    Rotates keys, handles rate limits, and parses nested JSON.
    """
    BASE_URL = "https://generativelanguage.googleapis.com/v1beta/models"

    def __init__(self):
        self.api_keys = self._load_keys()
        self.current_index = 0
        if not self.api_keys:
            print(f"{Fore.RED}❌ No GEMINI_API_KEYS found in .env!")
            raise ValueError("Missing Gemini API Keys")
        print(f"{Fore.GREEN}✅ Gemini REST Client Initialized with {len(self.api_keys)} Keys")

    def _load_keys(self) -> List[str]:
        # Support both plural (Twitter) and singular (Reddit) env var names
        keys = os.getenv("GEMINI_API_KEYS") or os.getenv("GEMINI_API_KEY", "")
        return [k.strip() for k in keys.split(",") if k.strip()]

    def _get_next_key(self) -> str:
        key = self.api_keys[self.current_index]
        self.current_index = (self.current_index + 1) % len(self.api_keys)
        return key

    async def analyze_tweet(self, tweet_text: str) -> Dict:
        """
        Analyzes a tweet using Gemini 2.0 Flash.
        Implements infinite retry on Rate Limits to ensure no lead is lost.
        """
        MODEL_ID = "gemini-2.0-flash" 

        prompt = f"""
        Act as a Senior Lead Generation Expert. Analyze this Tweet: '{tweet_text}'.
        
        1. Is this a Buyer? (True/False)
        2. Tier: Diamond (High Budget/Urgent), Gold (Standard), or Trash (Seller/Spam).
        3. Reason: Why?
        4. Sales Hook: Write a short, personalized DM opener (casual, no emojis).

        Output JSON ONLY:
        {{
        "is_buyer": bool,
        "tier": "Diamond/Gold/Trash",
        "reason": "Expert logic",
        "sales_hook": "A personalized opening line for the DM",
        "confidence": 1-100
        }}
        """

        payload = {
            "contents": [{
                "parts": [{"text": prompt}]
            }]
        }

        # Infinite Retry Loop for Rate Limits
        while True:
            # Try every key once per cycle
            for _ in range(len(self.api_keys)):
                key = self._get_next_key()
                url = f"{self.BASE_URL}/{MODEL_ID}:generateContent?key={key}"
                
                try:
                    async with aiohttp.ClientSession() as session:
                        async with session.post(url, json=payload, timeout=aiohttp.ClientTimeout(total=40)) as response:
                            if response.status == 200:
                                data = await response.json()
                                return self._parse_response(data)
                            elif response.status in [429, 503]:
                                print(f"{Fore.YELLOW}⚠️ Rate Limit on Key ...{key[-4:]}. Rotating...")
                                await asyncio.sleep(1) # Short hop to next key
                                continue
                            else:
                                text = await response.text()
                                print(f"{Fore.RED}❌ API Error {response.status}: {text[:100]}")
                                # Non-retriable error on this key, try next
                                continue
                except Exception as e:
                    print(f"{Fore.RED}Network error: {e}")
                    await asyncio.sleep(1)
            
            # If we exit the for loop, all keys failed. 
            print(f"{Fore.RED}🛑 All keys Rate Limited. Sleeping 20s...")
            await asyncio.sleep(20) # Deep backoff before retrying all keys

    def _parse_response(self, data: Dict) -> Dict:
        """Parses the nested JSON structure from Gemini."""
        try:
            raw_text = data["candidates"][0]["content"]["parts"][0]["text"]
            # Clean markdown code blocks if present
            clean_text = raw_text.replace("```json", "").replace("```", "").strip()
            return json.loads(clean_text)
        except (KeyError, IndexError, json.JSONDecodeError) as e:
            print(f"{Fore.RED}Failed to parse Gemini response: {e}")
            return {}

class DiscordClient:
    """
    Sends Rich Embeds to Discord Webhook with Freshness.
    """
    def __init__(self):
        self.webhook_url = os.getenv("DISCORD_WEBHOOK_URL")
        if not self.webhook_url:
            print(f"{Fore.YELLOW}⚠️ No DISCORD_WEBHOOK_URL found. Notifications disabled.")

    async def send_lead(self, lead_data: Dict, tweet_url: str, timestamp_obj: datetime = None):
        if not self.webhook_url:
            return

        tier = lead_data.get('tier', 'Unknown')
        color = 0x00FF00 if tier.upper() == 'DIAMOND' else 0xFFD700 # Green for Diamond, Gold for Gold

        # Calculate Freshness
        freshness = "Unknown"
        if timestamp_obj:
            now = datetime.now(timezone.utc)
            if timestamp_obj.tzinfo is None:
                timestamp_obj = timestamp_obj.replace(tzinfo=timezone.utc)
            diff = now - timestamp_obj
            minutes = int(diff.total_seconds() / 60)
            freshness = f"🔥 {minutes} mins ago" if minutes < 60 else f"{int(minutes/60)} hours ago"

        embed = {
            "title": f"💎 {tier.upper()} LEAD FOUND!",
            "description": lead_data.get('content'),
            "url": tweet_url,
            "color": color,
            "fields": [
                {"name": "Freshness", "value": freshness, "inline": True},
                {"name": "User", "value": lead_data.get('user_handle', 'Unknown'), "inline": True},
                {"name": "Reason", "value": lead_data.get('reason'), "inline": False},
                {"name": "Sales Hook", "value": lead_data.get('sales_hook'), "inline": False},
                {"name": "Confidence", "value": str(lead_data.get('confidence')), "inline": True}
            ],
            "footer": {"text": "TwitterStealth | Ghost Mode"}
        }

        payload = {"embeds": [embed]}

        try:
            print(f"{Fore.MAGENTA}🔔 Sending Discord Alert for {lead_data.get('user_handle')}...")
            async with aiohttp.ClientSession() as session:
                async with session.post(self.webhook_url, json=payload) as response:
                    if response.status not in [200, 204]:
                        print(f"{Fore.RED}❌ Failed to send Discord webhook: {response.status}")
                    else:
                        print(f"{Fore.GREEN}✅ Alert Sent!")
        except Exception as e:
            print(f"{Fore.RED}Discord Webhook Error: {e}")

class TwitterScraper:
    """
    Core engine using nodriver (undetected-chromedriver) and selectolax.
    """
    # GLOBAL NEGATIVE FILTERS
    NEGATIVE_FILTERS = ' -filter:retweets -"commissions open" -"slots open" -"sheet" -"raffle" -"selling" -"for sale" -"forsale" -"donations" -"ko-fi" -"check pinned"'

    SEARCH_CONFIG = {
        # ZONE 1: THE FURSUIT ECONOMY ($2k+) - From New
        "fursuit_economy": [
            '("ISO" OR "WTB" OR "looking for") ("fursuit maker" OR "head base" OR "partial suit" OR "digi legs")' + NEGATIVE_FILTERS,
            '("quote open" OR "slot trade" OR "payment plan") ("fursuit" OR "commission" OR "refurb")' + NEGATIVE_FILTERS,
            '("serious interest" OR "budget ready") ("kigurumi" OR "kigu" OR "fursuit quote")' + NEGATIVE_FILTERS
        ],

        # ZONE 2: VIRTUAL REALITY WHALES ($500+) - From New
        "vr_whales": [
            '("ISO" OR "WTB" OR "looking for") ("Rexouium" OR "Nardoragon" OR "Avali" OR "Protogen") ("retexture" OR "edit")' + NEGATIVE_FILTERS,
            '("need" OR "looking for") ("unity upload" OR "quest compatible" OR "physbones" OR "avatar edit")' + NEGATIVE_FILTERS,
            '("looking for") ("VRChat avatar" OR "3D model commission") ("budget" OR "paypal")' + NEGATIVE_FILTERS
        ],

        # ZONE 3: HIDDEN BUYERS (Auctions/Adopts) - From New (KILLER FEATURE)
        "adopts_hunting": [
            '("AB" OR "auto-buy" OR "SB" OR "starting bid" OR "OTA") ("adopt" OR "open auction")' + NEGATIVE_FILTERS,
            '("looking for" OR "ISO") ("humanoid adopt" OR "furry adopt") ("usd" OR "paypal")' + NEGATIVE_FILTERS,
            '("bid to adopt" OR "BTA") ("looking for") -filter:retweets'
        ],

        # ZONE 4: THE NEW MONEY (Cosplay & OF Agencies) - Saved from Old
        "hidden_economy": [
            '("WTB" OR "LF" OR "looking for") ("cosplay prop" OR "custom helmet" OR "EVA foam" OR "3D print armor") ("commission" OR "budget")' + NEGATIVE_FILTERS,
            '("hiring" OR "looking for") ("OF chatter" OR "OnlyFans manager" OR "thumbnail artist" OR "funnel builder") -filter:retweets'
        ],

        # ZONE 5: URGENCY & CON CRUNCH - From New
        "con_crunch": [
            '("pickup at" OR "deadline") ("Anthrocon" OR "MFF" OR "TFF" OR "FWA" OR "Furcon")' + NEGATIVE_FILTERS,
            '("rush fee" OR "urgent") ("con badge" OR "lanyard" OR "badge commission")' + NEGATIVE_FILTERS
        ],

        # ZONE 6: STREAMER & COMMERCIAL - From New
        "streamer_commercial": [
            '("commercial rights" OR "merch design") ("commission" OR "artist needed")' + NEGATIVE_FILTERS,
            '("looking for") ("live2d mama" OR "pngtuber" OR "emote batch") ("budget" OR "payment plan")' + NEGATIVE_FILTERS
        ],

        # ZONE 7: WEB DEV (Emergency Only) - From New
        "web_dev_emergency": [
            '("shopify broken" OR "site hacked" OR "stripe error") ("need help" OR "urgent")' + NEGATIVE_FILTERS,
            '("ecommerce site down" OR "web dev urgent") ("hiring" OR "fix")' + NEGATIVE_FILTERS
        ]
    }

    NEGATIVE_KEYWORDS_LIST = ["hire me", "my portfolio", "commission open", "nft", "selling", "art share", "for sale", "ko-fi", "donations"] # Auxiliary list for double-check

    def __init__(self):
        self.db = DatabaseManager()
        self.gemini = GeminiREST()
        self.discord = DiscordClient()
        self.browser = None
        self.tab = None 

    async def start_browser(self):
        """Initializes nodriver with persistent profile."""
        try:
            print(f"{Fore.MAGENTA}🚀 Launching Browser in Ghost Mode...")
            profile_path = os.path.abspath("./twitter_session")
            self.browser = await uc.start(
                user_data_dir=profile_path,
                browser_args=["--no-first-run", "--password-store=basic"]
            )
            print(f"{Fore.GREEN}✅ Browser Started.")
        except Exception as e:
            print(f"{Fore.RED}❌ Failed to start browser: {e}")
            raise

    async def human_jitter(self):
        """Randomized scrolling using JS evaluation."""
        if not self.tab: return
        try:
            scroll_amount = random.randint(400, 900)
            await self.tab.evaluate(f"window.scrollBy(0, {scroll_amount})")
            await asyncio.sleep(random.uniform(2.0, 4.0))

            if random.random() < 0.2:
                await self.tab.evaluate(f"window.scrollBy(0, -{random.randint(100, 300)})")
                await asyncio.sleep(random.uniform(1.0, 2.0))
        except Exception as e:
            pass

    async def parse_and_process(self):
        """Captures page HTML, parses with selectolax, and processes tweets."""
        try:
            if not self.tab: return

            content = await self.tab.get_content()
            tree = HTMLParser(content)
            
            tweets = tree.css("article[data-testid='tweet']")
            print(f"{Fore.CYAN}👀 Found {len(tweets)} tweets on current view.")
            
            for tweet in tweets:
                try:
                    user_handle_node = tweet.css_first("div[dir='ltr'] span")
                    user_handle = user_handle_node.text() if user_handle_node else "Unknown"
                    
                    text_node = tweet.css_first("div[data-testid='tweetText']")
                    tweet_text = text_node.text(strip=True) if text_node else ""
                    
                    time_node = tweet.css_first("time")
                    timestamp_str = time_node.attributes.get("datetime") if time_node else ""
                    
                    if not tweet_text: continue
                        
                    link_node = tweet.css_first("a[href*='/status/']")
                    post_id = link_node.attributes.get("href").split("/status/")[-1] if link_node else str(hash(tweet_text))

                    # 1. Check DB
                    if self.db.lead_exists(post_id): continue

                    # 2. Check 24h filter
                    timestamp_obj = None
                    if timestamp_str:
                        try:
                            timestamp_obj = datetime.fromisoformat(timestamp_str.replace("Z", "+00:00"))
                            if (datetime.now(timestamp_obj.tzinfo) - timestamp_obj).total_seconds() > 86400:
                                continue
                        except: pass

                    # 3. Keyword Filter
                    if any(bad in tweet_text.lower() for bad in self.NEGATIVE_KEYWORDS_LIST):
                        self.db.save_lead({
                            "post_id": post_id,
                            "user_handle": user_handle,
                            "content": tweet_text,
                            "tier": "Trash-Keyword",
                            "reason": "Negative Keyword Match",
                            "confidence": 0,
                            "sales_hook": "N/A"
                        })
                        print(f"{Fore.RED}🚫 Filtered (Keyword): {tweet_text[:40]}...")
                        continue

                    print(f"{Fore.YELLOW}🔍 Analyzing: {tweet_text[:50]}...")

                    # 4. Gemini Analysis
                    analysis = await self.gemini.analyze_tweet(tweet_text)
                    
                    tier = analysis.get("tier", "Unknown").upper()
                    
                    # Strict Whitelist Logic (Match Reddit System)
                    if tier not in ["DIAMOND", "GOLD"]:
                        self.db.save_lead({
                            "post_id": post_id,
                            "tier": tier if tier != "Unknown" else "TRASH", 
                            "reason": analysis.get("reason", "Filtered by AI"),
                            "confidence": 0
                        })
                        print(f"{Fore.RED}🗑️ Filtered: {tier}")
                        continue

                    # 5. Success - Save and Notify (Diamond/Gold ONLY)
                    lead_data = {
                        "post_id": post_id,
                        "user_handle": user_handle,
                        "content": tweet_text,
                        "tier": tier,
                        "reason": analysis.get("reason"),
                        "sales_hook": analysis.get("sales_hook"),
                        "confidence": analysis.get("confidence")
                    }
                    
                    self.db.save_lead(lead_data)
                    tweet_url = f"https://x.com{link_node.attributes.get('href')}" if link_node else "https://x.com"
                    
                    print(f"{Fore.GREEN}💎 LEAD FOUND: {user_handle}")
                    await self.discord.send_lead(lead_data, tweet_url, timestamp_obj)
                    
                    await asyncio.sleep(random.uniform(2, 5))

                except Exception as e:
                    continue

        except Exception as e:
            print(f"{Fore.RED}Error parsing page: {e}")

    async def search_loop(self):
        """Main loop: Iterates queries, navigates, and manages breaks."""
        query_count = 0
        
    async def search_loop(self):
        """Main loop: Iterates queries, navigates, and manages breaks."""
        query_count = 0
        from urllib.parse import quote
        
        while True:
            # Iterate through ZONES
            for zone, queries in self.SEARCH_CONFIG.items():
                print(f"\n{Fore.BLUE}=== ZONE: {zone} ===")
                random.shuffle(queries) # Shuffle queries within zone
                
                for query in queries:
                    try:
                        print(f"\n{Fore.BLUE}🔎 Searching: {query[:60]}...")
                        # Robust encoding for complex boolean queries
                        encoded_query = quote(query)
                        url = f"https://x.com/search?q={encoded_query}&f=live"
                        
                        self.tab = await self.browser.get(url)
                        
                        # Wait Time: Random 20-40 seconds to simulate reading (Volume Edition Rule)
                        wait_time = random.uniform(20, 40)
                        print(f"{Fore.CYAN}⏳ Reading feed for {int(wait_time)}s...")
                        await asyncio.sleep(wait_time)

                        # Deep Scroll for Volume
                        for _ in range(8): 
                            await self.human_jitter()
                            await self.parse_and_process()
                        
                        query_count += 1
                        
                        if query_count % 5 == 0:
                            break_time = random.randint(90, 120)
                            print(f"{Fore.MAGENTA}☕ Coffee Break! Sleeping for {break_time}s...")
                            await asyncio.sleep(break_time)
                    
                    except Exception as e:
                        print(f"{Fore.RED}Search loop error: {e}. Reloading...")
                        await asyncio.sleep(10)
            
            print(f"\n{Fore.MAGENTA}Cycle Complete. Resting 5 mins...")
            await asyncio.sleep(300)
            

async def main():
    print(f"{Fore.CYAN}--- TwitterStealth v2.0 (Reddit System Integrated) ---")
    scraper = TwitterScraper()
    
    try:
        await scraper.start_browser()
        
        print(f"{Fore.YELLOW}⏳ Session loaded. Starting search loop in 5s...")
        await asyncio.sleep(5)
        
        await scraper.search_loop()
        
    except Exception as e:
        print(f"{Fore.RED}❌ Critical Failure: {e}")
    finally:
        if scraper.browser:
            scraper.browser.stop()

if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        print(f"{Fore.RED}\n🛑 TwitterStealth stopped by user.")
    except Exception as e:
        print(f"{Fore.RED}\n💥 TwitterStealth crashed: {e}")
