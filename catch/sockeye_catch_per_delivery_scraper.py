#!/usr/bin/env python3

"""
Scrapes the ADF&G Bristol Bay harvest summary page for the 'Sockeye per Drift
Delivery' data and updates the 'sockeye_per_drift_delivery' table in Supabase.
"""

import os
import re
import requests
from bs4 import BeautifulSoup
from datetime import datetime
from dotenv import load_dotenv
from supabase import create_client, Client
from typing import Optional

def setup_environment():
    """
    Loads environment variables and initializes the Supabase client.
    Returns the Supabase client instance or None if setup fails.
    """
    print("--- Loading Environment and Initializing Client ---")
    load_dotenv()
    
    SUPABASE_URL = os.getenv("SUPABASE_URL")
    SUPABASE_KEY = os.getenv("SUPABASE_KEY")

    if not all([SUPABASE_URL, SUPABASE_KEY]):
        print("CRITICAL: SUPABASE_URL or SUPABASE_KEY not found in environment.")
        return None
    
    try:
        supabase = create_client(SUPABASE_URL, SUPABASE_KEY)
        print("✅ Supabase client initialized successfully.")
        return supabase
    except Exception as e:
        print(f"❌ ERROR: Failed to initialize Supabase client: {e}")
        return None

def fetch_district_ids(supabase: Client) -> dict[str, str]:
    """
    Fetches all districts from the database and returns a mapping of
    district name to its UUID.
    """
    print("Fetching district IDs from the database...")
    try:
        response = supabase.table("districts").select("id, name").execute()
        district_map = {item['name']: item['id'] for item in response.data}
        print(f"✅ Found {len(district_map)} districts.")
        return district_map
    except Exception as e:
        print(f"❌ ERROR: Could not fetch districts: {e}")
        return {}

def scrape_sockeye_data(url: str) -> tuple[Optional[datetime.date], list[dict]]:
    """
    Scrapes the 'Sockeye per Drift Delivery' table from the provided URL.
    Returns the report date and a list of scraped records.
    """
    print(f"Scraping Sockeye per Drift Delivery data from: {url}")
    
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/98.0.4758.102 Safari/537.36"
    }
    
    try:
        response = requests.get(url, headers=headers)
        response.raise_for_status()
        soup = BeautifulSoup(response.text, "html.parser")

        # Find the heading containing "Sockeye per Drift Delivery for:"
        heading_text_pattern = re.compile(r'Sockeye per Drift Delivery for:\s*(\d{2}-\d{2}-\d{4})')
        heading = soup.find(lambda tag: tag.name in ['h2', 'h3', 'h4'] and heading_text_pattern.search(tag.get_text()))
        
        if not heading:
            print("❌ ERROR: Could not find the 'Sockeye per Drift Delivery for:' heading.")
            return None, []

        # Extract the date from the heading's text
        date_match = heading_text_pattern.search(heading.get_text())
        if not date_match:
            print("❌ ERROR: Could not parse date from the heading.")
            return None, []
        
        report_date_str = date_match.group(1)
        report_date = datetime.strptime(report_date_str, '%m-%d-%Y').date()
        print(f"✅ Found report date in heading: {report_date}")

        # Find the next table after this heading
        table = heading.find_next("table")
        if not table:
            print("❌ ERROR: Could not find the table following the heading.")
            return report_date, []

        scraped_records = []
        # Find all rows in the table body
        for row in table.find('tbody').find_all('tr'):
            cells = [cell.get_text(strip=True) for cell in row.find_all(['td', 'th'])]
            
            # Skip header rows or rows that don't have the expected 2 columns
            if len(cells) != 2 or "district" in cells[0].lower():
                continue

            try:
                record = {
                    'district_name': cells[0],
                    'sockeye_per_delivery': int(cells[1].replace(',', '') or 0),
                }
                scraped_records.append(record)
            except (ValueError, IndexError) as e:
                print(f"  WARN: Skipping row due to parsing error: {cells}. Error: {e}")

        print(f"✅ Successfully scraped {len(scraped_records)} sockeye per delivery records.")
        return report_date, scraped_records
        
    except requests.RequestException as e:
        print(f"❌ ERROR: Failed to fetch the webpage: {e}")
        return None, []
    except Exception as e:
        print(f"❌ ERROR: An unexpected error occurred during scraping: {e}")
        return None, []

def update_sockeye_data_in_db(supabase: Client, report_date: datetime.date, scraped_data: list[dict], district_map: dict):
    """
    Deletes any existing data for the report_date and inserts the new data.
    """
    if not scraped_data:
        print("No scraped data to process. Aborting database update.")
        return False
    
    if not district_map:
        print("District ID map is empty. Cannot map data to database. Aborting.")
        return False
        
    print(f"Preparing to update 'sockeye_per_drift_delivery' for date: {report_date}...")

    # Define a mapping for known name discrepancies if any (similar to other scraper)
    name_mapping = { "Naknek-Kvichak": "Naknek/Kvichak" }

    # 1. First, delete any existing records for this specific report date.
    try:
        print(f"  Deleting existing records for {report_date} to prevent duplicates...")
        delete_response = supabase.table("sockeye_per_drift_delivery").delete().eq("report_date", str(report_date)).execute()
        print(f"  ✅ Cleared existing data for the day (if any).")
    except Exception as e:
        print(f"❌ ERROR: Failed to clear daily records: {e}")
        return False

    # 2. Prepare records for insertion by replacing district name with district_id
    records_to_insert = []
    for record in scraped_data:
        scraped_name = record['district_name']
        db_district_name = name_mapping.get(scraped_name, scraped_name)
        
        if db_district_name in district_map:
            db_record = {
                'report_date': str(report_date),
                'district_id': district_map[db_district_name],
                'sockeye_per_delivery': record['sockeye_per_delivery']
            }
            records_to_insert.append(db_record)
        else:
            print(f"  WARN: Skipping record for unknown district: '{scraped_name}' (mapped to '{db_district_name}')")

    if not records_to_insert:
        print("No valid records to insert after mapping districts. Aborting.")
        return False
        
    # 3. Insert new records in a single batch
    try:
        print(f"  Inserting {len(records_to_insert)} new records...")
        insert_response = supabase.table("sockeye_per_drift_delivery").insert(records_to_insert).execute()
        print(f"✅ Successfully inserted {len(insert_response.data)} records.")
        return True
    except Exception as e:
        print(f"❌ ERROR: Failed to insert new records: {e}")
        return False

def main():
    """
    Main function to orchestrate scraping and updating the DB.
    """
    start_time = datetime.now()
    print(f"Starting Sockeye per Drift Delivery Scraper at {start_time.isoformat()}...")

    supabase = setup_environment()
    if not supabase:
        return

    district_map = fetch_district_ids(supabase)
    
    report_date, scraped_data = scrape_sockeye_data("https://www.adfg.alaska.gov/index.cfm?adfg=commercialbyareabristolbay.harvestsummary")
    
    # Only proceed if the scrape was successful and returned data
    if report_date and scraped_data:
        update_sockeye_data_in_db(supabase, report_date, scraped_data, district_map)
    else:
        print("Scraping was unsuccessful or returned no data. No changes made to the database.")

    print(f"\n--- Scraper Finished ---")
    print(f"Total time taken: {datetime.now() - start_time}")

if __name__ == "__main__":
    main() 