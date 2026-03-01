def scrape_table(page, selector="table.grid"):
    results = []
    
    # Wait for the table to actually exist in the DOM
    try:
        page.wait_for_selector(selector, timeout=5000)
    except:
        print(f"⚠️ Warning: Table {selector} not found on this page.")
        return results

    table = page.locator(selector)
    headers = [header.inner_text().strip() for header in table.locator("thead th").all()]

    rows = table.locator("tbody tr").all()
    for index, row in enumerate(rows):
        try:
            cells = [cell.inner_text().strip() for cell in row.locator("td").all()]
            
            if len(cells) == len(headers):
                row_dict = dict(zip(headers, cells))
                results.append(row_dict)
            else:
                print(f"⏩ Skipping row {index}: Column mismatch (Expected {len(headers)}, got {len(cells)})")
                
        except Exception as e:
            print(f"❌ Error parsing row {index}: {e}")
            continue # Keep going even if one row is weird
            
    return results