#!/usr/bin/env python3

"""
Scrapes the ADF&G Bristol Bay harvest summary page for daily fleet registration
data ("boat counts") and updates the 'drift_fleet_status' table in Supabase.
"""

import os
import requests
from bs4 import BeautifulSoup
from datetime import datetime
from dotenv import load_dotenv, find_dotenv
from supabase import create_client, Client
import json

def setup_environment():
    """
    Loads environment variables and initializes the Supabase client.
    Returns the Supabase client instance or None if setup fails.
    """
    print("--- Loading Environment and Initializing Client ---")
    
    # Load .env file if it exists (for local development)
    load_dotenv()
    
    SUPABASE_URL = os.getenv("SUPABASE_URL")
    SUPABASE_KEY = os.getenv("SUPABASE_KEY")

    if not all([SUPABASE_URL, SUPABASE_KEY]):
        print("CRITICAL: SUPABASE_URL or SUPABASE_KEY not found in environment.")
        print("         Check .env file or cloud environment variables.")
        return None
    
    print("✅ Credentials found. Initializing Supabase client...")
    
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

def scrape_registration_data(url: str) -> list[dict]:
    """
    Scrapes the 'Registrations as of' table from the provided URL.
    """
    print(f"Scraping registration data from: {url}")
    
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/98.0.4758.102 Safari/537.36"
    }
    
    try:
        response = requests.get(url, headers=headers)
        response.raise_for_status()
        soup = BeautifulSoup(response.text, "html.parser")

        # Find the heading containing "Registrations as of:"
        heading = soup.find(lambda tag: tag.name in ['h2', 'h3', 'h4'] and 'Registrations as of:' in tag.get_text())
        if not heading:
            print("❌ ERROR: Could not find the 'Registrations as of:' heading.")
            return []

        # Find the next table after this heading
        table = heading.find_next("table")
        if not table:
            print("❌ ERROR: Could not find the table following the registrations heading.")
            return []

        scraped_records = []
        # Find all rows in the table body, skipping the header row
        for row in table.find('tbody').find_all('tr')[1:]:
            cells = [cell.get_text(strip=True) for cell in row.find_all(['td', 'th'])]
            
            # Skip rows that don't have the expected number of columns or are the 'Total' row
            if len(cells) != 7 or "total" in cells[0].lower():
                continue
            
            # --- START: Enhanced Logging for Debugging ---
            # If this is the Egegik row, print its raw cell data.
            if "Egegik" in cells[0]:
                print("\n--- DEBUG: Raw Data for Egegik ---")
                print(f"  Raw Cells: {cells}")
            # --- END: Enhanced Logging ---

            # Map scraped data to a dictionary
            try:
                record = {
                    'district_name': cells[0],
                    'permits_now': int(cells[1] or 0),
                    'permits_48h': int(cells[2] or 0),
                    'boats_now': int(cells[3] or 0),
                    'boats_48h': int(cells[4] or 0),
                    'd_permits_now': int(cells[5] or 0), # 'DBoats' likely means Drift Permits
                    'd_permits_48h': int(cells[6] or 0)
                }
                scraped_records.append(record)

                # --- START: Enhanced Logging for Debugging ---
                # If this is the Egegik row, print the structured record.
                if "Egegik" in record['district_name']:
                    print("  Structured Record for Egegik:")
                    print(f"  {json.dumps(record, indent=2)}")
                    print("--- END DEBUG ---\n")
                # --- END: Enhanced Logging ---

            except (ValueError, IndexError) as e:
                print(f"  WARN: Skipping row due to parsing error: {cells}. Error: {e}")

        print(f"✅ Successfully scraped {len(scraped_records)} registration records.")
        return scraped_records
        
    except requests.RequestException as e:
        print(f"❌ ERROR: Failed to fetch the webpage: {e}")
        return []
    except Exception as e:
        print(f"❌ ERROR: An unexpected error occurred during scraping: {e}")
        return []

def update_fleet_status_in_db(supabase: Client, scraped_data: list[dict], district_map: dict):
    """
    Wipes the drift_fleet_status table and inserts the new data.
    """
    if not scraped_data:
        print("No scraped data to process. Aborting database update.")
        return False
    
    if not district_map:
        print("District ID map is empty. Cannot map data to database. Aborting.")
        return False
        
    print("Preparing to update 'drift_fleet_status' table...")

    # Define a mapping for known name discrepancies between the website and the database.
    # Key: Name found on the website. Value: Name as it exists in the 'districts' table.
    name_mapping = {
        "Naknek-Kvichak": "Naknek/Kvichak"
    }

    # 1. Truncate the table by deleting all existing rows
    try:
        print("  Deleting all existing records from 'drift_fleet_status'...")
        # Using neq (not equal to) a dummy UUID is a common way to delete all rows
        delete_response = supabase.table("drift_fleet_status").delete().neq("district_id", "00000000-0000-0000-0000-000000000000").execute()
        print("  ✅ Table cleared.")
    except Exception as e:
        print(f"❌ ERROR: Failed to clear the table: {e}")
        return False

    # 2. Prepare records for insertion by replacing district name with district_id
    records_to_insert = []
    for record in scraped_data:
        scraped_name = record['district_name']
        # Use the mapped name if it exists, otherwise use the original scraped name.
        db_district_name = name_mapping.get(scraped_name, scraped_name)
        
        if db_district_name in district_map:
            db_record = {
                'district_id': district_map[db_district_name],
                'permits_now': record['permits_now'],
                'permits_48h': record['permits_48h'],
                'boats_now': record['boats_now'],
                'boats_48h': record['boats_48h'],
                'd_permits_now': record['d_permits_now'],
                'd_permits_48h': record['d_permits_48h']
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
        insert_response = supabase.table("drift_fleet_status").insert(records_to_insert).execute()
        print(f"✅ Successfully inserted {len(insert_response.data)} records.")
        return True
    except Exception as e:
        print(f"❌ ERROR: Failed to insert new records: {e}")
        # Consider logging the failed `records_to_insert` payload for debugging
        return False

def main():
    """
    Main function to orchestrate scraping fleet registrations and updating the DB.
    """
    start_time = datetime.now()
    print(f"Starting Boat Count Scraper at {start_time.isoformat()}...")

    supabase = setup_environment()
    if not supabase:
        return # Exit if client fails to initialize

    # Fetch the mapping of district names to UUIDs
    district_map = fetch_district_ids(supabase)
    
    # Scrape the registration data from the web page
    scraped_data = scrape_registration_data("https://www.adfg.alaska.gov/index.cfm?adfg=commercialbyareabristolbay.harvestsummary")
    
    # Update the database with the new data
    update_fleet_status_in_db(supabase, scraped_data, district_map)

    print(f"\n--- Scraper Finished ---")
    print(f"Total time taken: {datetime.now() - start_time}")

if __name__ == "__main__":
    main()
