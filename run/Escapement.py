import requests
import os
import pandas as pd
from io import StringIO

# Session to maintain cookies and state
session = requests.Session()

# Headers (assuming they remain the same; adjust if Network tab shows differences)
headers = {
    'Content-Type': 'application/x-www-form-urlencoded',
    'User-Agent': 'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/134.0.0.0 Safari/537.36',
    'X-OBIPS-AJAX': '1',
    'X-OBIPS-ClientBin': 'e7B1jjyubAw',  # Replace if dynamic/new value from Network tab
}

# Step 1: Initialize session with the new target page
initial_url = "https://oceanak-public.adfg.alaska.gov/analytics/saw.dll?Go&Path=%2Fshared%2FCommercial%20Fisheries%2FPublic%20Web%2FRegion%20II%2FSalmon%2FEscapement%2FBB%20Sockeye%20Fish%20Counts%20-%20Mariner%202&options=fdr"
response = session.get(initial_url, headers=headers)

# Extract _scid from cookies (fallback value from your original script)
scid = session.cookies.get('_scid', 'pEvuZe5mnE*duDWtbwir')

# Step 2: Export the CSV
export_url = "https://oceanak-public.adfg.alaska.gov/analytics/saw.dll?Download"
export_payload = {
    "Path": "/shared/Commercial Fisheries/Public Web/Region II/Salmon/Escapement/BB Sockeye Fish Counts - Mariner 2",
    "Format": "csv",
    "ViewID": "o:go~r:report~v:compoundView!1~v:pivotTableView!1",  # Assuming same view structure
    "_scid": scid,
    "icharset": "utf-8"
}
response = session.get(export_url, headers=headers, params=export_payload)

# Step 3: Save the CSV
if response.status_code == 200 and "csv" in response.headers.get("Content-Type", "").lower():
    csv_content = response.text
    df = pd.read_csv(StringIO(csv_content))
    
    # Filter for 2024 data only
    df_2024 = df[df['Count Year'] == 2024]
    
    # Ensure column names match the reference CSV
    df_2024.columns = ['Stream Name', 'Count Daily', 'Species Desc', 'Count Date', 'Count Year']
    
    download_dir = os.path.abspath("downloads")
    os.makedirs(download_dir, exist_ok=True)
    file_path = os.path.join(download_dir, "Escapement.csv")
    df_2024.to_csv(file_path, index=False)
    print(f"2024 CSV data downloaded to: {file_path}")
else:
    print(f"Export failed. Status: {response.status_code}, Content-Type: {response.headers.get('Content-Type')}")
    print("Response content (first 500 chars):", response.text[:500])