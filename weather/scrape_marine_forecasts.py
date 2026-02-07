#!/usr/bin/env python3
import os
import re
import requests
from supabase import create_client, Client
from dotenv import load_dotenv
from datetime import datetime

# Load environment variables
load_dotenv()

# Supabase credentials
SUPABASE_URL = os.getenv("SUPABASE_URL")
SUPABASE_KEY = os.getenv("SUPABASE_KEY")

# Validate environment variables
if not SUPABASE_URL or not SUPABASE_KEY:
    raise ValueError("Missing required environment variables: SUPABASE_URL and SUPABASE_KEY must be set in .env file")

# List of zone IDs to scrape
ZONE_IDS = [
    "PKZ756", # Let's focus on one zone for debugging
    "PKZ757",
    "PKZ758",
    "PKZ759",
    "PKZ760",
    "PKZ761",
    "PKZ762",
]

# User agent for requests
HEADERS = {
    'User-Agent': '(BearByte Marine Forecast Scraper, contact@bearbyte.com)',
    'Accept': 'text/html'
}

def parse_marine_forecast_text(text_content: str, zone_id: str) -> dict:
    """Parse the marine forecast plain text file to extract forecast data and advisories."""
    print(f"  DEBUG: Starting text parsing for zone {zone_id}...")
    data = {
        'zone_name': '',
        'advisories': [],
        'forecast': []
    }

    lines = text_content.splitlines()
    parsing_forecast = False
    sequence = 0

    zone_header_pattern = re.compile(rf"{zone_id.upper()}-\d+-")
    forecast_line_pattern = re.compile(r"^\.([A-Z ]+)\.\.\.(.*)") # Matches lines like .TODAY...
    advisory_line_pattern = re.compile(r"^\.\.\.(.*)\.\.\.$") # Matches lines like ...SMALL CRAFT...

    for i, line in enumerate(lines):
        line = line.strip()
        if not line:
            continue

        # Find Zone Name (line after the zone header PKZxxx-...)
        if zone_header_pattern.match(line) and i + 1 < len(lines):
            data['zone_name'] = lines[i+1].strip().rstrip('-') # Remove trailing hyphen if present
            print(f"  DEBUG: Found zone name: {data['zone_name']}")
            parsing_forecast = True # Start looking for advisories/forecasts after this
            continue

        if parsing_forecast:
            # Check for Advisories (lines starting and ending with ...)
            advisory_match = advisory_line_pattern.match(line)
            if advisory_match:
                advisory_text = advisory_match.group(1).strip()
                data['advisories'].append(advisory_text)
                print(f"  DEBUG: Found advisory: {advisory_text}")
                continue # Continue to next line after finding an advisory

            # Check for Forecast Periods (lines starting with .PERIOD...)
            forecast_match = forecast_line_pattern.match(line)
            if forecast_match:
                period_name = forecast_match.group(1).strip()
                forecast_text = forecast_match.group(2).strip()
                print(f"    DEBUG: Found Period: {period_name}, Text: {forecast_text[:50]}...")

                wind_direction = ''
                wind_speed = 0
                wave_height = 0
                
                # More robust regex for wind: handles variations like NE, N, variable, light
                # Looks for "[direction] wind [speed1] kt", optionally "[speed2] kt" later
                wind_match = re.search(r'([NSEW]+|Variable|Light)\s+wind\s.*?(\d+)(?:\s+(?:to|kt\s+to|diminishing\s+to|increasing\s+to|becoming)\s+(\d+))?\s*kt', forecast_text, re.IGNORECASE)
                if wind_match:
                    wind_direction = wind_match.group(1).upper()
                    if wind_direction == "LIGHT":
                        wind_speed = 5 # Assume light wind is ~5 kts
                        wind_direction = "Variable" # Represent light as Variable
                    elif wind_direction == "VARIABLE":
                        wind_speed = int(wind_match.group(3)) if wind_match.group(3) else int(wind_match.group(2)) # Variable 10 kt
                    else: # N, S, E, W, NE, etc.
                        wind_speed = int(wind_match.group(3)) if wind_match.group(3) else int(wind_match.group(2)) # Take the higher speed if range given

                # More robust regex for waves: handles "X ft", "X to Y ft", "X feet"
                wave_match = re.search(r'Seas\s+(\d+)(?:\s+(?:to)\s+(\d+))?\s*(?:ft|feet)', forecast_text, re.IGNORECASE)
                if wave_match:
                    wave_height = int(wave_match.group(2)) if wave_match.group(2) else int(wave_match.group(1)) # Take higher wave height if range
                            
                data['forecast'].append({
                    'sequence': sequence,
                    'name': period_name,
                    'text': forecast_text,
                    'windDirection': wind_direction,
                    'windSpeed': wind_speed,
                    'waveHeight': wave_height
                })
                sequence += 1
            # Stop parsing forecast lines if we hit the end marker '$$'
            elif line == "$$":
                parsing_forecast = False
                print("  DEBUG: Found end marker '$$'.")
                break
        else:
            pass # Still looking for the zone header
                
    print(f"  DEBUG: Finished parsing. Found {len(data['forecast'])} forecast periods.")
    return data

def fetch_and_store_forecast(supabase: Client, zone_id: str):
    """Fetch, parse, and store forecast for a single zone."""
    print(f"Processing zone: {zone_id}...")
    normalized_zone_id_upper = zone_id.upper()
    normalized_zone_id_lower = zone_id.lower()
    # Use the new text file endpoint
    marine_forecast_url = f"https://tgftp.nws.noaa.gov/data/forecasts/marine/coastal/pk/{normalized_zone_id_lower}.txt"
    try:
        response = requests.get(marine_forecast_url, headers=HEADERS, timeout=30)
        response.raise_for_status() # Raise an exception for bad status codes (e.g., 404)
        
        text_content = response.text # Get the text content
        
        # Call the new text parser
        parsed_data = parse_marine_forecast_text(text_content, zone_id)
        
        if not parsed_data['forecast']:
            print(f"  WARNING: No forecast data found or parsed for zone {zone_id}. Skipping database update.")
            # --- DEBUG: Print parsing results ---
            print(f"  DEBUG: Parsed Zone Name: {parsed_data.get('zone_name', 'Not found')}")
            print(f"  DEBUG: Parsed Advisories: {parsed_data.get('advisories', [])}")
            # --- END DEBUG ---
            return
            
        # Start transaction (optional, but good practice)
        # Note: Supabase Python client doesn't have explicit transactions like SQL
        # We perform delete then inserts.
        
        # 1. Delete old forecasts for this zone
        print(f"  Deleting old forecasts for {zone_id}...")
        delete_res = supabase.table('marine_forecasts').delete().eq('zone_id', normalized_zone_id_upper).execute()
        # print(f"  Delete result: {delete_res}")
        
        # 2. Insert new forecast metadata
        print(f"  Inserting new forecast metadata for {zone_id}...")
        forecast_insert_res = supabase.table('marine_forecasts').insert({
            'zone_id': normalized_zone_id_upper,
            'zone_name': parsed_data['zone_name'] # Use the potentially improved name
        }).execute()
        
        if not forecast_insert_res.data or len(forecast_insert_res.data) == 0:
             error_detail = forecast_insert_res.error if hasattr(forecast_insert_res, 'error') else 'No data returned'
             raise Exception(f"Failed to insert forecast metadata: {error_detail}")
             
        forecast_id = forecast_insert_res.data[0]['id']
        print(f"  New forecast ID: {forecast_id}")

        # 3. Insert advisories
        if parsed_data['advisories']:
            print(f"  Inserting {len(parsed_data['advisories'])} advisories...")
            advisories_to_insert = [
                {'forecast_id': forecast_id, 'advisory_text': text}
                for text in parsed_data['advisories']
            ]
            supabase.table('marine_forecast_advisories').insert(advisories_to_insert).execute()

        # 4. Insert forecast periods
        if parsed_data['forecast']:
            print(f"  Inserting {len(parsed_data['forecast'])} forecast periods...")
            periods_to_insert = [
                {
                    'forecast_id': forecast_id,
                    'sequence': period['sequence'],
                    'period_name': period['name'],
                    'forecast_text': period['text'],
                    'wind_direction': period.get('windDirection', ''), # Use .get for safety
                    'wind_speed_kts': period.get('windSpeed', 0),
                    'wave_height_ft': period.get('waveHeight', 0)
                }
                for period in parsed_data['forecast']
            ]
            supabase.table('marine_forecast_periods').insert(periods_to_insert).execute()
            
        print(f"  Successfully updated forecast for zone {zone_id}")
        
    except requests.exceptions.RequestException as e:
        print(f"  ERROR fetching data for {zone_id}: {e}")
    except Exception as e:
        print(f"  ERROR processing or storing data for {zone_id}: {e}")
        import traceback
        traceback.print_exc() # Print full traceback for errors

def main():
    """Main function to scrape forecasts for all defined zones."""
    print(f"Starting marine forecast scraping at {datetime.now().isoformat()}...")
    supabase = create_client(SUPABASE_URL, SUPABASE_KEY)
    
    for zone_id in ZONE_IDS:
        fetch_and_store_forecast(supabase, zone_id)
        
    print(f"Finished scraping at {datetime.now().isoformat()}.")

if __name__ == "__main__":
    main() 