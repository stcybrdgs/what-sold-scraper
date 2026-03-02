import sys
import os
import json
from datetime import datetime
from dotenv import load_dotenv
from supabase import create_client
from playwright.sync_api import sync_playwright
from deepdiff import DeepDiff

# 1. SETUP & CREDENTIALS
load_dotenv()

URL = os.getenv("SUPABASE_URL")
KEY = os.getenv("SUPABASE_KEY")
STORE = os.getenv("WHAT_SOLD_STORE")
DEALER = os.getenv("WHAT_SOLD_DEALER")
PASS = os.getenv("WHAT_SOLD_PASS")

# Safety Check
missing_vars = [name for name, val in [
    ("SUPABASE_URL", URL), ("SUPABASE_KEY", KEY), 
    ("WHAT_SOLD_STORE", STORE), ("WHAT_SOLD_DEALER", DEALER), ("WHAT_SOLD_PASS", PASS)
] if not val]

if missing_vars:
    print(f"❌ Error: Missing .env variables: {', '.join(missing_vars)}")
    exit()

supabase = create_client(URL, KEY)

# 2. HELPERS (The "Universal Translators")

def clean_val(val):
    if not val or str(val).strip() == "":
        return 0
    clean = str(val).replace("$", "").replace(",", "").strip()
    try:
        return float(clean)
    except:
        return 0

def format_date(date_str):
    """Converts MM/DD or MM/DD/YYYY to YYYY-MM-DD for Supabase"""
    if not date_str or str(date_str).strip() == "":
        return None
    date_str = str(date_str).strip()
    current_year = datetime.now().year
    try:
        if len(date_str) <= 5: # Handles MM/DD
            return datetime.strptime(f"{date_str}/{current_year}", "%m/%d/%Y").strftime("%Y-%m-%d")
        return datetime.strptime(date_str, "%m/%d/%Y").strftime("%Y-%m-%d")
    except:
        return None

# TODO: write a script to xform the field key to a field name instead of hardcoding this mapping (or use a more flexible schema in the DB)
def map_vendor_to_db(s):
    """DRY: Maps raw vendor row to DB schema for both Current and History"""
    return {
        "inv_no": str(s.get("Inv No")),
        "inv_date": format_date(s.get("Inv Date")),
        "inv_type": s.get("Inv Type"),
        "item_no": s.get("Item No"),
        "item_description": s.get("Item Description"),
        "pay_type": s.get("Pay Type"),
        "qty": clean_val(s.get("Qty")),
        "retail_price": clean_val(s.get("Retail Price")),
        "selling_price": clean_val(s.get("Selling Price")),
        "cr_fees": clean_val(s.get("Cr. Fees")),
        "comm_fees": clean_val(s.get("Comm. Fees")),
        "net_check": clean_val(s.get("Net Check")),
        "lay_acct": s.get("Lay Acct")
    }

# 3. DATABASE LOGIC

def save_to_supabase(data):
    # A. CURRENT SALES: Wipe & Reload
    print("🔄 Refreshing current_sales (Wipe & Reload)...")
    vendor_current = [map_vendor_to_db(s) for s in data.get("current_sales", [])]
    supabase.table("current_sales").delete().neq("id", 0).execute()
    if vendor_current:
        supabase.table("current_sales").insert(vendor_current).execute()
        print(f"✅ Refreshed {len(vendor_current)} rows in current_sales.")

    # B. HISTORY: DeepDiff Delta + Repetition Logic
    print("🔍 Checking History delta (DeepDiff)...")
    db_res = supabase.table("history").select("*").execute()
    db_clean = [{k: v for k, v in r.items() if k not in ['id', 'created_at']} for r in db_res.data]
    vendor_history_clean = [map_vendor_to_db(s) for s in data.get("history", [])]

    # Use report_repetition=True to catch the "Missing 3" identical rows
    diff = DeepDiff(db_clean, vendor_history_clean, ignore_order=True, report_repetition=True)
    
    new_history_rows = []
    # Catch standard added items
    if 'iterable_item_added' in diff:
        new_history_rows.extend(list(diff['iterable_item_added'].values()))
    
    # Catch identical rows that were increased (the repetition fix)
    if 'repetition_change' in diff:
        for val in diff['repetition_change'].values():
            if 'new_repeat_increase' in val:
                for _ in range(val['new_repeat_increase']):
                    new_history_rows.append(val['value'])

    if new_history_rows:
        supabase.table("history").insert(new_history_rows).execute()
        print(f"✅ Added {len(new_history_rows)} NEW rows to history.")
    else:
        print("✨ History is already up to date.")

    # C. SETTLEMENTS: Wipe & Reload (Bypasses SQL Constraint Errors)
    if data.get("settlements"):
        print("🚀 Refreshing settlements (Wipe & Reload)...")
        s_rows = [{
            "check_no": str(x.get("Settle No")), 
            "check_date": format_date(x.get("Set. Date")), 
            "amount": clean_val(x.get("Net Check"))
        } for x in data["settlements"]]
        supabase.table("settlements").delete().neq("id", 0).execute()
        supabase.table("settlements").insert(s_rows).execute()
        print(f"✅ Refreshed settlements.")

    # D. SUMMARY: Metadata
    if data.get("metadata"):
        print("📊 Updating summary metadata...")
        m = data["metadata"]
        supabase.table("sales_summary").insert({
            "last_update": m.get("last_update"), 
            "est_check": clean_val(m.get("est_check")), 
            "dealer_name": m.get("dealer_name")
        }).execute()

# 4. SCRAPER LOGIC

def scrape_table(page):
    data = []
    table = page.query_selector("table")
    if not table: return data
    headers = [th.inner_text().strip() for th in table.query_selector_all("th")]
    rows = table.query_selector_all("tr")[1:]
    for row in rows:
        cols = row.query_selector_all("td")
        if len(cols) == len(headers):
            data.append({headers[i]: cols[i].inner_text().strip() for i in range(len(headers))})
    return data

def run_sync():
    sales_data = {"metadata": {}, "current_sales": [], "history": [], "settlements": []}
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=False)
        page = browser.new_page()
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
            for label, key in [("Current Sales", "current_sales"), ("History", "history"), ("Settlements", "settlements")]:
                print(f"📂 Scraping {label}...")
                page.click(f'a:has-text("{label}")')
                page.wait_for_load_state("networkidle")
                sales_data[key] = scrape_table(page)
            browser.close()
            return sales_data
        except Exception as e:
            print(f"❌ Scraping failed: {e}")
            browser.close()
            return None

if __name__ == "__main__":
# Check if we passed "--test" as an argument
    is_test_mode = "--test" in sys.argv

    if is_test_mode:
        print("🧪 RUNNING IN TEST MODE (Using Mock Data)")
        mock_path = os.path.join("tests", "mock_vendor_data.json")
        
        if os.path.exists(mock_path):
            with open(mock_path, "r") as f:
                results = json.load(f)
        else:
            print(f"❌ Error: Mock file not found at {mock_path}")
            exit()
    else:
        print("🚀 RUNNING IN LIVE MODE (Scraping Vendor Portal)")
        results = run_sync()

    if results:
        save_to_supabase(results)
        print("✨ Sync Complete.")