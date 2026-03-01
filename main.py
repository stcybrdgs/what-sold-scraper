import os
import json
from datetime import datetime
from dotenv import load_dotenv
from supabase import create_client, Client
from playwright.sync_api import sync_playwright
from scraper_utils import scrape_table

# Load environment variables
load_dotenv()
STORE = os.getenv("WHAT_SOLD_STORE")
DEALER = os.getenv("WHAT_SOLD_DEALER")
PASS = os.getenv("WHAT_SOLD_PASS")
URL = os.getenv("SUPABASE_URL")
KEY = os.getenv("SUPABASE_KEY")

# Initialize Supabase
supabase: Client = create_client(URL, KEY)

def format_date(date_str):
    """Dynamically converts MM/DD to YYYY-MM-DD"""
    if not date_str or '/' not in date_str:
        return None
    
    current_year = datetime.now().year
    month, day = date_str.split('/')
    
    # Logic: If it's January but the date is December, it's likely from last year
    if datetime.now().month == 1 and month == "12":
        current_year -= 1
        
    return f"{current_year}-{month.zfill(2)}-{day.zfill(2)}"

def clean_val(val):
    """Removes currency symbols and commas for numeric storage"""
    return float(val.replace('$', '').replace(',', '').strip())

def save_to_supabase(data):
    print("🔍 Checking for new Invoice IDs...")
    
    # 1. Get the set of all unique Invoice Nos already in the database
    existing_db_records = supabase.table("sales_entries").select("inv_no").execute()
    existing_inv_nos = {r['inv_no'] for r in existing_db_records.data}

    new_rows = []
    
    # 2. Filter vendor data: only keep rows where the inv_no is NOT in our DB set
    for s in data["current_sales"]:
        vendor_inv_no = s["Inv No"]
        
        if vendor_inv_no not in existing_inv_nos:
            new_rows.append({
                "inv_no": vendor_inv_no,
                "inv_date": format_date(s["Inv Date"]),
                "item_no": s["Item No"],
                "description": s["Item Description"],
                "selling_price": clean_val(s["Selling Price"]),
                "net_check": clean_val(s["Net Check"]),
                "type": "current"
            })

    # 3. Batch insert only the genuinely new invoices
    if new_rows:
        supabase.table("sales_entries").insert(new_rows).execute()
        print(f"✅ Success! Added {len(new_rows)} rows from new invoices.")
    else:
        print("☕ No new invoices found on the vendor site.")

def run_sync():
    sales_data = {"metadata": {}, "current_sales": [], "history": [], "settlements": []}

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=False)
        page = browser.new_page()

        # Login
        page.goto("https://www.what-sold.com/login.php")
        page.fill("#storeid", STORE)
        page.fill("#dealerno", DEALER)
        page.fill("#password", PASS)
        page.click('button[type="submit"]')

        try:
            page.wait_for_selector('text=Logout', timeout=8000)
            sales_data["metadata"] = {
                "last_update": page.locator('div.label:has-text("Update:") + div.value').inner_text(),
                "est_check": page.locator('div.label:has-text("Amount:") + div.value').inner_text(),
                "dealer_name": page.locator('div.label:has-text("Dealer Name:") + div.value').inner_text()
            }
        except:
            print("❌ Login failed.")
            browser.close()
            return None

        # Tab Crawl
        for tab, key in [("Current Sales", "current_sales"), ("History", "history"), ("Settlements", "settlements")]:
            print(f"📂 Scraping {tab}...")
            page.click(f'a:has-text("{tab}")')
            page.wait_for_load_state("networkidle")
            sales_data[key] = scrape_table(page)

        page.click('a:has-text("Logout")')
        browser.close()
        return sales_data

if __name__ == "__main__":
    scraped_data = run_sync()
    if scraped_data:
        save_to_supabase(scraped_data)
        print("✨ Database and JSON sync complete!")