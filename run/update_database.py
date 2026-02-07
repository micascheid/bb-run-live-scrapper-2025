import os
import pandas as pd
from io import StringIO
import requests

from bs4 import BeautifulSoup
import json
import time
from datetime import datetime
from dotenv import load_dotenv

# Load environment variables
load_dotenv()

# Supabase credentials
SUPABASE_URL = os.getenv("SUPABASE_URL")
SUPABASE_KEY = os.getenv("SUPABASE_KEY")

# Validate environment variables
if not SUPABASE_URL or not SUPABASE_KEY:
    raise ValueError("Missing required environment variables: SUPABASE_URL and SUPABASE_KEY must be set in .env file")

# Edge Function URLs
ESCAPEMENT_CREATE_URL = f"{SUPABASE_URL}/functions/v1/escapement/create"
INSEASON_HARVEST_CREATE_URL = f"{SUPABASE_URL}/functions/v1/in-season-harvest/create"
TOTAL_RUN_CREATE_URL = f"{SUPABASE_URL}/functions/v1/total-run/create"

# Truncate endpoints
ESCAPEMENT_TRUNCATE_URL = f"{SUPABASE_URL}/functions/v1/escapement/truncate"
INSEASON_HARVEST_TRUNCATE_URL = f"{SUPABASE_URL}/functions/v1/in-season-harvest/truncate"
TOTAL_RUN_TRUNCATE_URL = f"{SUPABASE_URL}/functions/v1/total-run/truncate"

# Max retries for API operations
MAX_RETRIES = 3
RETRY_DELAY = 2  # seconds

# Table-specific batch sizes
BATCH_SIZE_ESCAPEMENT = 30  # Much smaller batch size for escapement
BATCH_SIZE_INSEASON = 100
BATCH_SIZE_TOTALRUN = 100

# Headers for Edge Function calls
def get_headers():
    return {
        'Content-Type': 'application/json',
        'Authorization': f'Bearer {SUPABASE_KEY}',
        'apikey': SUPABASE_KEY
    }

def inspect_record(record, index):
    """Debug function to inspect a record's properties in detail"""
    print(f"\n--- DETAILED INSPECTION OF RECORD #{index} ---")
    print(f"Type: {type(record)}")
    
    # Check if it's a dictionary
    if isinstance(record, dict):
        print("Keys:", list(record.keys()))
        
        # Check each required field
        for field in ['stream_name', 'count_daily', 'count_cumulative', 'species_desc', 'count_date', 'count_year']:
            value = record.get(field, "MISSING")
            value_type = type(value).__name__ if field in record else "N/A"
            print(f"  {field}: {value} (Type: {value_type})")
        
        # Special check for date format
        if 'count_date' in record:
            print(f"  count_date length: {len(str(record['count_date']))}")
            print(f"  count_date raw value: '{record['count_date']}'")
    else:
        print(f"Record is not a dictionary: {record}")
    
    print("Full record:")
    print(json.dumps(record, indent=2))
    print("--- END OF RECORD INSPECTION ---\n")

def scrape_escapement_data():
    """
    Scrape escapement data from the Alaska DFG website.
    Returns list of records ready for the database.
    """
    print("Scraping escapement data...")
    
    # Session to maintain cookies and state
    session = requests.Session()

    # Headers
    headers = {
        'Content-Type': 'application/x-www-form-urlencoded',
        'User-Agent': 'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/134.0.0.0 Safari/537.36',
        'X-OBIPS-AJAX': '1',
        'X-OBIPS-ClientBin': 'e7B1jjyubAw',
    }

    # Step 1: Initialize session with the target page
    initial_url = "https://oceanak-public.adfg.alaska.gov/analytics/saw.dll?Go&Path=%2Fshared%2FCommercial%20Fisheries%2FPublic%20Web%2FRegion%20II%2FSalmon%2FEscapement%2FBB%20Sockeye%20Fish%20Counts%20-%20Mariner%202&options=fdr"
    response = session.get(initial_url, headers=headers)

    # Extract _scid from cookies
    scid = session.cookies.get('_scid', 'pEvuZe5mnE*duDWtbwir')

    # Step 2: Export the CSV
    export_url = "https://oceanak-public.adfg.alaska.gov/analytics/saw.dll?Download"
    export_payload = {
        "Path": "/shared/Commercial Fisheries/Public Web/Region II/Salmon/Escapement/BB Sockeye Fish Counts - Mariner 2",
        "Format": "csv",
        "ViewID": "o:go~r:report~v:compoundView!1~v:pivotTableView!1",
        "_scid": scid,
        "icharset": "utf-8"
    }
    response = session.get(export_url, headers=headers, params=export_payload)

    # Step 3: Parse the CSV data directly to records
    if response.status_code == 200 and "csv" in response.headers.get("Content-Type", "").lower():
        csv_content = response.text
        df = pd.read_csv(StringIO(csv_content))
        
        # Debug: Print raw CSV content
        print("\n=== RAW CSV DATA (FIRST 5 ROWS) ===")
        print(df.head(5))
        print("=== END OF RAW CSV DATA ===\n")
        
        # Filter for 2024 data onlyhttps://www.adfg.alaska.gov/index.cfm?adfg=commercialbyareabristolbay.harvestsummary
        df_2024 = df[df['Count Year'] == 2025]
        
        # Rename columns to match schema (assuming no cumulative column in source)
        df_2024.columns = ['stream_name', 'count_daily', 'species_desc', 'count_date', 'count_year']
        
        # Convert to DataFrame with proper types
        df_2024['count_daily'] = pd.to_numeric(df_2024['count_daily'], errors='coerce').fillna(0).astype(int)
        df_2024['count_date'] = pd.to_datetime(df_2024['count_date'], errors='coerce')
        df_2024['count_year'] = pd.to_numeric(df_2024['count_year'], errors='coerce').fillna(0).astype(int)
        
        # Sort by stream and date to calculate cumulative values correctly
        df_2024 = df_2024.sort_values(['stream_name', 'count_date'])
        
        # Calculate cumulative counts for each stream
        df_2024['count_cumulative'] = df_2024.groupby('stream_name')['count_daily'].cumsum()
        
        # Debug: Print DataFrame after processing
        print("\n=== PROCESSED DATAFRAME (FIRST 20 ROWS) ===")
        print(df_2024.head(20))
        print("=== END OF PROCESSED DATAFRAME ===\n")
        
        # Convert to list of records
        records = []
        for idx, row in df_2024.iterrows():
            # Create record with explicit type conversion and null handling
            record = {
                'stream_name': str(row['stream_name']) if pd.notna(row['stream_name']) else "",
                'count_daily': int(row['count_daily']) if pd.notna(row['count_daily']) else 0,
                'count_cumulative': int(row['count_cumulative']) if pd.notna(row['count_cumulative']) else 0,
                'species_desc': str(row['species_desc']) if pd.notna(row['species_desc']) else "",
                'count_date': str(row['count_date']) if pd.notna(row['count_date']) else "",
                'count_year': 2024
            }
            
            # Validate the record before adding
            is_valid = all([
                record['stream_name'],
                record['species_desc'],
                record['count_date'],
                isinstance(record['count_daily'], int),
                isinstance(record['count_cumulative'], int),
                isinstance(record['count_year'], int) and record['count_year'] > 0
            ])
            
            if is_valid:
                records.append(record)
            else:
                print(f"WARNING: Skipping invalid record at row {idx}:")
                print(json.dumps(record, indent=2))
        
        # Sort records by date
        records.sort(key=lambda x: x['count_date'])
        
        # Special focus on index 14
        if len(records) > 14:
            print("\n=== DETAILED INSPECTION OF INDEX 14 ===")
            print("Record at index 14:")
            inspect_record(records[14], 14)
            
            # Also print raw dataframe row if possible
            try:
                raw_index = df_2024.index[df_2024['count_date'] == records[14]['count_date']]
                if len(raw_index) > 0:
                    print("Original DataFrame row:")
                    print(df_2024.loc[raw_index[0]])
            except Exception as e:
                print(f"Could not retrieve original DataFrame row: {e}")
            
            # Print surrounding records for context
            print("\nSurrounding records:")
            if len(records) > 13:
                print("Record at index 13:")
                print(json.dumps(records[13], indent=2))
            if len(records) > 15:
                print("Record at index 15:")
                print(json.dumps(records[15], indent=2))
            print("=== END OF INDEX 14 INSPECTION ===\n")
        
        # Special inspection of specific indices for debugging
        if len(records) >= 30:  # Ensure we have enough records
            print("\n=== EXAMINING SPECIFIC RECORDS FOR DEBUGGING ===")
            # Examine records at indices 10, 14, and 21
            for index in [10, 14, 21]:
                if index < len(records):
                    inspect_record(records[index], index)
            print("=== END OF RECORD INSPECTION ===\n")
        
        print(f"Scraped {len(records)} escapement records")
        return records
    else:
        print(f"Escapement data export failed. Status: {response.status_code}")
        return []

def scrape_inseason_data():
    """
    Scrape in-season harvest data from the Alaska DFG website.
    Returns list of records ready for the database.
    """
    print("Scraping in-season harvest data...")
    
    # Session to maintain cookies and state
    session = requests.Session()

    # Headers
    headers = {
        'Content-Type': 'application/x-www-form-urlencoded',
        'User-Agent': 'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/134.0.0.0 Safari/537.36',
        'X-OBIPS-AJAX': '1',
        'X-OBIPS-ClientBin': 'e7B1jjyubAw',
    }

    # Step 1: Initialize session by loading the page
    initial_url = "https://oceanak-public.adfg.alaska.gov/analytics/saw.dll?Go&Path=%2Fshared%2FCommercial%20Fisheries%2FPublic%20Web%2FRegion%20II%2FSalmon%2FBristol%20Bay%2FBBAY%20-%20Harvest%20-%20Season%20To%20Date%20-%20Confidential%20-%20Binned%20-%20Mariner%202&options=fdr"
    response = session.get(initial_url, headers=headers)

    # Extract _scid from cookies
    scid = session.cookies.get('_scid', 'pEvuZe5mnE*duDWtbwir')

    # Step 2: Export the CSV directly
    export_url = "https://oceanak-public.adfg.alaska.gov/analytics/saw.dll?Download"
    export_payload = {
        "Path": "/shared/Commercial Fisheries/Public Web/Region II/Salmon/Bristol Bay/BBAY - Harvest - Season To Date - Confidential - Binned - Mariner 2",
        "Format": "csv",
        "ViewID": "o:go~r:report~v:compoundView!1~v:pivotTableView!1",
        "_scid": scid,
        "icharset": "utf-8"
    }
    response = session.get(export_url, headers=headers, params=export_payload)

    # Step 3: Parse the CSV data directly to records
    if response.status_code == 200 and "csv" in response.headers.get("Content-Type", "").lower():
        csv_content = response.text
        df = pd.read_csv(StringIO(csv_content))
        
        # Rename columns to match schema
        df.columns = ['catch_year', 'district_name', 'species_desc', 'count', 'deliveries']
        
        # Convert to list of records
        records = []
        for _, row in df.iterrows():
            records.append({
                'catch_year': int(row['catch_year']),
                'district_name': row['district_name'],
                'species_desc': row['species_desc'],
                'count': int(row['count']),
                'deliveries': int(row['deliveries'])
            })
        
        print(f"Scraped {len(records)} in-season harvest records")
        return records
    else:
        print(f"In-season harvest data export failed. Status: {response.status_code}")
        return []

def scrape_total_run_data():
    """
    Scrape total run summary data from the Alaska DFG website.
    Returns list of records ready for the database.
    """
    print("Scraping total run summary data...")
    
    url = "https://www.adfg.alaska.gov/index.cfm?adfg=commercialbyareabristolbay.harvestsummary"

    # Common browser-like user agent
    headers = {
        "User-Agent": (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) "
            "Chrome/98.0.4758.102 Safari/537.36"
        )
    }

    try:
        response = requests.get(url, headers=headers)
        if not response.ok:
            print(f"Error fetching data from {url}, status code: {response.status_code}")
            return []

        soup = BeautifulSoup(response.text, "html.parser")

        # Locate the heading that contains "Total Run Summary"
        target_heading = None
        for h in soup.find_all(["h2", "h3", "h4"]):
            if "Total Run Summary" in h.get_text():
                target_heading = h
                break

        if not target_heading:
            print("Could not find heading containing 'Total Run Summary'")
            return []

        # Find the next table after the heading
        table = target_heading.find_next("table")
        if not table:
            print("Could not find the table after 'Total Run Summary' heading")
            return []

        # Extract headers from the first row
        headers_list = []
        header_row = table.find("tr")
        for th in header_row.find_all(["th", "td"]):
            headers_list.append(th.get_text(strip=True))

        # Extract table rows directly to records
        records = []
        for row in table.find_all("tr")[1:]:  # skip header row
            cells = row.find_all(["td", "th"])
            if len(cells) == len(headers_list):
                # Create a dictionary mapping headers to cell values
                row_data = {}
                for i, cell in enumerate(cells):
                    header = headers_list[i].lower().replace(" ", "_")
                    # Clean and convert numeric values
                    value = cell.get_text(strip=True).replace(",", "")
                    row_data[header] = value
                
                # Create record conforming to the database schema
                record = {
                    'district': row_data['district'],
                    'catch_daily': int(row_data['catch_daily']),
                    'catch_cumulative': int(row_data['catch_cumulative']),
                    'escapement_daily': int(row_data['escapement_daily']),
                    'escapement_cumulative': int(row_data['escapement_cumulative']),
                    'in_river_estimate': int(row_data['in-river_estimate']) if 'in-river_estimate' in row_data else 0,
                    'total_run': int(row_data['total_run'])
                }
                records.append(record)

        # --- NEW: Conditional check on the 'Totals:' row ---
        # Find the 'Totals:' row in the scraped data.
        totals_record = next((r for r in records if r.get('district') == 'Totals:'), None)

        # If the 'Totals:' row exists and its 'total_run' is 0, abort the update.
        if totals_record and totals_record.get('total_run') == 0:
            print("INFO: 'Totals:' row has a total_run of 0. "
                  "Skipping update for 'total run' table to prevent inserting incomplete data.")
            return []
        # --- END NEW ---

        # Ensure all core districts are present, even if not scraped
        required_districts = ['Ugashik', 'Egegik', 'Naknek-Kvichak', 'Nushagak', 'Togiak']
        found_districts = {rec['district'] for rec in records}

        for district_name in required_districts:
            if district_name not in found_districts:
                print(f"  INFO: '{district_name}' not found in scraped data. Creating default record.")
                default_record = {
                    'district': district_name,
                    'catch_daily': 0,
                    'catch_cumulative': 0,
                    'escapement_daily': 0,
                    'escapement_cumulative': 0,
                    'in_river_estimate': 0,
                    'total_run': 0
                }
                records.append(default_record)

        print(f"Scraped and defaulted {len(records)} total run records")
        return records
    
    except Exception as e:
        print(f"Error scraping total run data: {e}")
        return []

def truncate_table(truncate_url, table_name):
    """
    Truncate (delete all records from) the specified table.
    """
    print(f"Truncating {table_name} table...")

    try:
        # Send the DELETE request with the required confirmation code
        response = requests.delete(
            truncate_url,
            headers=get_headers(),
            json={"confirmation": "DELETE_ALL_RECORDS"}
        )
        response.raise_for_status()
        result = response.json()
        
        if result.get('success', False):
            print(f"Successfully truncated {table_name} table")
            return True
        else:
            print(f"Failed to truncate {table_name} table: {result.get('error', 'Unknown error')}")
            return False
            
    except Exception as e:
        print(f"Error truncating {table_name} table: {e}")
        return False

def insert_records_in_batches(records, create_url, table_name, batch_size):
    """
    Insert records in batches to the specified table via Edge Function.
    Now sends records in true batches with diagnostic output.
    """
    if not records:
        print(f"No {table_name} records to insert.")
        return False
    
    print(f"Inserting {len(records)} {table_name} records in batches of {batch_size}...")
    
    # Process records in true batches
    success_count = 0
    total_batches = (len(records) + batch_size - 1) // batch_size
    
    for i in range(0, len(records), batch_size):
        batch = records[i:i+batch_size]
        batch_success = False
        batch_number = i // batch_size + 1
        
        print(f"Sending batch {batch_number}/{total_batches} ({len(batch)} records)...")
        
        # If this is the first batch of escapement data, inspect each record
        if table_name == "escapement" and batch_number == 1:
            print("\n=== VALIDATING BATCH RECORDS ===")
            for idx, record in enumerate(batch):
                # Check if the record has all required fields
                missing_fields = []
                for field in ['stream_name', 'count_daily', 'count_cumulative', 'species_desc', 'count_date', 'count_year']:
                    if field not in record or record[field] is None or record[field] == "":
                        missing_fields.append(field)
                
                if missing_fields:
                    print(f"Record #{idx} is missing fields: {', '.join(missing_fields)}")
                    inspect_record(record, idx)
            print("=== END OF BATCH VALIDATION ===\n")
            
            # Save first batch for inspection
            with open("first_batch.json", "w") as f:
                json.dump(batch, f, indent=2)
            print(f"Saved first batch to first_batch.json for inspection")
        
        # Try with retries
        for attempt in range(MAX_RETRIES):
            try:
                # Send the entire batch at once
                response = requests.post(
                    create_url,
                    headers=get_headers(),
                    json=batch  # Send the entire batch array
                )
                
                # Try to get response details even if status code is not 200
                try:
                    result = response.json()
                    response_text = json.dumps(result, indent=2)
                except:
                    response_text = response.text[:500] + "..." if len(response.text) > 500 else response.text
                
                response.raise_for_status()
                
                # Parse the batch response
                if result.get('success', False):
                    success_count += result.get('successful', 0)
                    print(f"Successfully processed batch {batch_number}/{total_batches}: " +
                          f"{result.get('successful', 0)}/{len(batch)} records succeeded")
                    
                    # If there were partial failures, log them
                    if result.get('failed', 0) > 0 and result.get('errors'):
                        print("Partial batch failure. Examining errors:")
                        for error in result.get('errors', []):
                            error_index = error.get('index', -1)
                            error_msg = error.get('error', 'Unknown error')
                            print(f"  Error at index {error_index}: {error_msg}")
                            
                            # Inspect the problematic record
                            if error_index >= 0 and error_index < len(batch):
                                inspect_record(batch[error_index], f"{batch_number}:{error_index}")
                    
                    batch_success = True
                    break
                else:
                    print(f"Batch {batch_number} failed: {result.get('error', 'Unknown error')}")
                    if attempt < MAX_RETRIES - 1:
                        print(f"Retrying batch {batch_number} (attempt {attempt+1}/{MAX_RETRIES})...")
                        time.sleep(RETRY_DELAY)
                
            except Exception as e:
                print(f"Error processing batch {batch_number} (attempt {attempt+1}/{MAX_RETRIES}): {e}")
                print(f"Response: {response_text if 'response_text' in locals() else 'No response text available'}")
                
                if attempt < MAX_RETRIES - 1:
                    print(f"Retrying batch {batch_number}...")
                    time.sleep(RETRY_DELAY)
        
        if not batch_success:
            print(f"Failed to process batch {batch_number} after {MAX_RETRIES} attempts")
            # If this is the escapement table, let's save a sample of the failed batch for diagnosis
            if table_name == "escapement" and 'response' in locals():
                sample_file = f"failed_batch_{batch_number}.json"
                with open(sample_file, "w") as f:
                    json.dump(batch[:5], f, indent=2)  # Save first 5 records
                print(f"Saved sample of failed batch to {sample_file}")
    
    print(f"{table_name.capitalize()} insert completed. {success_count}/{len(records)} records processed successfully.")
    return success_count > 0

def update_table_with_fresh_data(scrape_function, truncate_url, create_url, table_name):
    """
    Full update process: scrape fresh data, truncate table, insert new data.
    Only truncates if scraping was successful and returned data.
    """
    # Step 1: Scrape fresh data
    print(f"\nUpdating {table_name} table...")
    records = scrape_function()
    
    # Step 2: Only proceed if we have data
    if not records:
        print(f"No {table_name} data was scraped. Keeping existing data in database.")
        return False
    
    # Step 3: Truncate the table
    if not truncate_table(truncate_url, table_name):
        print(f"Truncation failed for {table_name} table. Aborting update.")
        return False
    
    # Step 4: Insert new records with table-specific batch size
    batch_size = {
        "escapement": BATCH_SIZE_ESCAPEMENT,
        "in-season harvest": BATCH_SIZE_INSEASON,
        "total run": BATCH_SIZE_TOTALRUN
    }.get(table_name, 50)  # Default to 50 if table name not found
    
    return insert_records_in_batches(records, create_url, table_name, batch_size)

def main():
    """
    Main function to orchestrate the data scraping and database updates via Edge Functions.
    """
    print(f"Starting database update at {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    
    # Update escapement table
    escapement_result = update_table_with_fresh_data(
        scrape_escapement_data,
        ESCAPEMENT_TRUNCATE_URL,
        ESCAPEMENT_CREATE_URL,
        "escapement"
    )
    
    # Update in-season harvest table
    inseason_result = update_table_with_fresh_data(
        scrape_inseason_data,
        INSEASON_HARVEST_TRUNCATE_URL,
        INSEASON_HARVEST_CREATE_URL,
        "in-season harvest"
    )
    
    # Update total run table
    total_run_result = update_table_with_fresh_data(
        scrape_total_run_data,
        TOTAL_RUN_TRUNCATE_URL,
        TOTAL_RUN_CREATE_URL,
        "total run"
    )
    
    # Print summary
    print(f"\nUpdate completed at {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    print(f"Escapement data update: {'Success' if escapement_result else 'Failed'}")
    print(f"In-season harvest data update: {'Success' if inseason_result else 'Failed'}")
    print(f"Total run data update: {'Success' if total_run_result else 'Failed'}")

if __name__ == "__main__":
    main() 