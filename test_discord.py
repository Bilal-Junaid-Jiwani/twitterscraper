import os
import aiohttp
import asyncio
from dotenv import load_dotenv

load_dotenv()

DISCORD_WEBHOOK_URL = os.getenv("DISCORD_WEBHOOK_URL")

async def send_test_alert():
    if not DISCORD_WEBHOOK_URL:
        print("❌ DISCORD_WEBHOOK_URL not found in .env")
        return

    print(f"🔗 Testing Webhook: {DISCORD_WEBHOOK_URL[:30]}...")
    
    embed = {
        "title": "🔔 TwitterStealth Test Alert",
        "description": "This is a test message from TwitterStealth Scraper.",
        "color": 0x00ff00,
        "fields": [
            {"name": "Status", "value": "Working", "inline": True},
            {"name": "Time", "value": "Now", "inline": True}
        ],
        "footer": {"text": "TwitterStealth | Ghost Mode"}
    }
    
    try:
        async with aiohttp.ClientSession() as session:
            async with session.post(DISCORD_WEBHOOK_URL, json={"embeds": [embed]}) as response:
                if response.status == 204:
                    print("✅ Webhook Sent Successfully!")
                else:
                    print(f"❌ Failed to send webhook. Status: {response.status}")
                    print(await response.text())
    except Exception as e:
        print(f"❌ Error sending webhook: {e}")

if __name__ == "__main__":
    asyncio.run(send_test_alert())
