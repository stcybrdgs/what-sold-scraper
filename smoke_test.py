import os
from playwright.sync_api import sync_playwright
from dotenv import load_dotenv

# Load credentials from .env
load_dotenv()
STORE = os.getenv("WHAT_SOLD_STORE")
DEALER = os.getenv("WHAT_SOLD_DEALER")
PASS = os.getenv("WHAT_SOLD_PASS")

def test_connection():
    with sync_playwright() as p:
        print("🚀 Starting browser...")
        browser = p.chromium.launch(headless=False) # Watch it happen!
        page = browser.new_page()

        print(f"🔗 Navigating to What-Sold for Store {STORE}...")
        page.goto("https://www.what-sold.com/login.php")

        print("⌨️  Filling credentials...")
        page.fill("#storeid", STORE)
        page.fill("#dealerno", DEALER)
        page.fill("#password", PASS)
        page.click('button[type="submit"]')

        # Wait for the dashboard to load
        try:
            page.wait_for_selector('text=Logout', timeout=8000)
            print("✅ Login Successful!")
            
            # Grab the two metadata points
            update_time = page.locator('div.label:has-text("Last System Update:") + div.value').inner_text()
            est_check = page.locator('div.label:has-text("Current Estimated Check Amount:") + div.value').inner_text()
            
            print(f"📊 Dashboard Check:")
            print(f"   - Last Update: {update_time}")
            print(f"   - Est. Check: {est_check}")
            
        except Exception as e:
            print(f"❌ Login failed or selectors timed out: {e}")
            # Take a screenshot so we can see what the error looked like
            page.screenshot(path="error_debug.png")
            print("📸 Check error_debug.png to see what happened.")

        browser.close()

if __name__ == "__main__":
    test_connection()
    