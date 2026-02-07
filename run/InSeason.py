import requests
import os
import pandas as pd
from io import StringIO

# Session to maintain cookies and state
session = requests.Session()

# Headers from the captured requests
headers = {
    'Content-Type': 'application/x-www-form-urlencoded',
    'User-Agent': 'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/134.0.0.0 Safari/537.36',
    'X-OBIPS-AJAX': '1',
    'X-OBIPS-ClientBin': 'e7B1jjyubAw',  # May vary; might need dynamic retrieval
}

# Step 1: Initialize session by loading the page
initial_url = "https://oceanak-public.adfg.alaska.gov/analytics/saw.dll?Go&Path=%2Fshared%2FCommercial%20Fisheries%2FPublic%20Web%2FRegion%20II%2FSalmon%2FBristol%20Bay%2FBBAY%20-%20Harvest%20-%20Season%20To%20Date%20-%20Confidential%20-%20Binned%20-%20Mariner%202&options=fdr"
response = session.get(initial_url, headers=headers)

# Extract _scid from cookies or response if needed (assuming it's in cookies)
scid = session.cookies.get('_scid', 'pEvuZe5mnE*duDWtbwir')  # Fallback to captured value

# Step 2: Export the CSV directly (no year selection needed)
export_url = "https://oceanak-public.adfg.alaska.gov/analytics/saw.dll?Download"
export_payload = {
    "Path": "/shared/Commercial Fisheries/Public Web/Region II/Salmon/Bristol Bay/BBAY - Harvest - Season To Date - Confidential - Binned - Mariner 2",
    "Format": "csv",
    "ViewID": "o:go~r:report~v:compoundView!1~v:pivotTableView!1",  # Assuming same view structure; adjust if needed
    "_scid": scid,
    "icharset": "utf-8"
}
response = session.get(export_url, headers=headers, params=export_payload)

# Step 3: Save the CSV as-is
if response.status_code == 200 and "csv" in response.headers.get("Content-Type", "").lower():
    # Parse CSV content
    csv_content = response.text
    df = pd.read_csv(StringIO(csv_content))

    # Save the CSV without modifications
    download_dir = os.path.abspath("downloads")
    os.makedirs(download_dir, exist_ok=True)
    file_path = os.path.join(download_dir, "InSeason.csv")
    df.to_csv(file_path, index=False)
    print(f"CSV downloaded to: {file_path}")
else:
    print(f"Export failed. Status: {response.status_code}, Content-Type: {response.headers.get('Content-Type')}")
    print("Response content (first 500 chars):", response.text[:500])  # For debugging