#!/usr/bin/env python3

"""
Script to scrape Port Moller Test Fishery "Catch Update" PDFs from the web,
parse them, and upload the daily catch index data to Supabase.
Uses OpenAI's GPT-4o model.
"""

import os
import json
from datetime import datetime
import requests
from bs4 import BeautifulSoup
from urllib.parse import urljoin
import fitz  # PyMuPDF
from supabase import create_client, Client
from dotenv import load_dotenv, find_dotenv
import openai

# --- Production-Aware Environment Loading ---
# This approach works for both local development (with a .env file)
# and for production environments like Render (which use injected environment variables).

# Attempt to find and load a .env file.
# If it's not found (e.g., in production), load_dotenv() will not raise an error.
print("--- Loading Environment ---")
load_dotenv() 
print("Completed environment loading step.")

# Supabase & OpenAI Credentials
SUPABASE_URL = os.getenv("SUPABASE_URL")
SUPABASE_KEY = os.getenv("SUPABASE_KEY")
OPENAI_API_KEY = os.getenv("OPENAI_API_KEY")

# Validate credentials
print("\n--- Verifying Credentials ---")
if not SUPABASE_URL: print("❌ Variable 'SUPABASE_URL' NOT FOUND in environment.")
if not SUPABASE_KEY: print("❌ Variable 'SUPABASE_KEY' NOT FOUND in environment.")
if not OPENAI_API_KEY: print("❌ Variable 'OPENAI_API_KEY' NOT FOUND in environment.")
if not all([SUPABASE_URL, SUPABASE_KEY, OPENAI_API_KEY]):
    print("CRITICAL: One or more required environment variables are missing. Aborting.")
    print("         Please check your .env file (for local development) or your Environment Variables in your cloud provider's dashboard.")
    exit()
print("✅ All required credentials found in environment.")

# Initialize Clients
try:
    openai_client = openai.OpenAI(api_key=OPENAI_API_KEY)
    print("DEBUG: OpenAI client initialized.")
except Exception as e:
    print(f"ERROR: Failed to initialize OpenAI client: {e}")
    openai_client = None

try:
    supabase_client: Client = create_client(SUPABASE_URL, SUPABASE_KEY)
    print("DEBUG: Supabase client initialized.")
except Exception as e:
    print(f"ERROR: Failed to initialize Supabase client: {e}")
    supabase_client = None

# --- Configuration ---
BBSRI_URL = "https://www.bbsri.org/inseason-data"
LLM_OUTPUTS_DIR = "llm_outputs_pm_index"
DOWNLOADED_PDFS_DIR = "downloaded_pm_index_pdfs"

def get_catch_update_pdf_infos(page_url: str) -> list[tuple[str, str, datetime.date]]:
    """
    Fetches 'Catch Update' PDF links and their dates from the BBSRI inseason data page.
    """
    print(f"INFO: Scraping Catch Update PDF links from {page_url}")
    pdf_infos = []
    try:
        headers = {'User-Agent': 'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/91.0.4472.114 Safari/537.36'}
        response = requests.get(page_url, headers=headers, timeout=15)
        response.raise_for_status()
        soup = BeautifulSoup(response.content, "html.parser")

        # Find the h4 heading for "Daily Catch Updates"
        heading = soup.find('h4', string='Daily Catch Updates')
        if not heading:
            print("ERROR: Could not find the 'Daily Catch Updates' heading. Page structure may have changed.")
            return []
        
        # The table is the next sibling of the heading's parent div
        table = heading.find_next('table')
        if not table:
            print("ERROR: Could not find the table immediately after the 'Daily Catch Updates' heading.")
            return []

        for row in table.find_all('tr'):
            cols = row.find_all('td')
            if len(cols) == 2:
                link_cell, date_cell = cols
                a_tag = link_cell.find('a')
                if a_tag:
                    link_text = a_tag.get_text(strip=True)
                    # We only care about links that start with "Catch Update"
                    if link_text.lower().startswith('catch update'):
                        href = a_tag.get('href')
                        date_str = date_cell.get_text(strip=True)
                        try:
                            absolute_url = urljoin(page_url, href)
                            report_date = datetime.strptime(date_str, '%B %d, %Y').date()
                            pdf_infos.append((link_text, absolute_url, report_date))
                            print(f"  Found potential report: '{link_text}' ({report_date}) -> {absolute_url}")
                        except (ValueError, TypeError) as e:
                            print(f"  WARN: Could not parse date '{date_str}' or create URL for link '{link_text}': {e}")
    except requests.RequestException as e:
        print(f"ERROR: Failed to fetch page {page_url}: {e}")
    except Exception as e:
        print(f"ERROR: An unexpected error occurred while scraping PDF links: {e}")
    
    print(f"INFO: Found {len(pdf_infos)} potential 'Catch Update' PDFs.")
    return pdf_infos

def download_pdf(pdf_url: str, save_dir: str) -> str | None:
    """Downloads a PDF from a URL and saves it locally."""
    if not os.path.exists(save_dir):
        os.makedirs(save_dir)
    pdf_filename = os.path.join(save_dir, pdf_url.split("/")[-1])
    try:
        headers = {'User-Agent': 'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/91.0.4472.114 Safari/537.36'}
        response = requests.get(pdf_url, headers=headers, stream=True, timeout=30)
        response.raise_for_status()
        with open(pdf_filename, 'wb') as f:
            for chunk in response.iter_content(chunk_size=8192):
                f.write(chunk)
        print(f"  SUCCESS: Downloaded {pdf_filename}")
        return pdf_filename
    except requests.RequestException as e:
        print(f"  ERROR: Failed to download PDF {pdf_url}: {e}")
        return None

def extract_text_from_pdf(pdf_path: str) -> str:
    """Extracts all text from a given PDF file."""
    try:
        with fitz.open(pdf_path) as doc:
            return "".join(page.get_text("text") for page in doc)
    except Exception as e:
        print(f"  ERROR: Failed to extract text from {os.path.basename(pdf_path)}: {e}")
        return ""

def load_llm_prompt(prompt_file: str = "./port_moller_index/extract_port_moller_index.md") -> str:
    """Loads the LLM system prompt from a file."""
    try:
        with open(prompt_file, 'r') as f:
            return f.read()
    except Exception as e:
        print(f"ERROR: Could not read LLM prompt file {prompt_file}: {e}")
        return ""

def process_pdf_with_llm(pdf_text: str, pdf_filename: str, system_prompt: str) -> dict | None:
    """Sends PDF text to OpenAI LLM for parsing and structuring."""
    try:
        completion = openai_client.chat.completions.create(
            model="gpt-4o", response_format={"type": "json_object"},
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": f"Here is the content of the PDF file named '{pdf_filename}':\n\n{pdf_text}"}
            ],
            max_tokens=2048
        )
        response_text = completion.choices[0].message.content.strip()
        return json.loads(response_text) if response_text else None
    except Exception as e:
        print(f"  ERROR: OpenAI API call failed for {pdf_filename}: {e}")
        return None

def store_index_data_in_supabase(llm_data: dict) -> bool:
    """Stores Port Moller catch index data (summary and per-station) in Supabase."""
    report_date = llm_data.get("report_date")
    overall_index = llm_data.get("overall_daily_catch_index")
    stations_data = llm_data.get("stations", [])

    if not report_date or overall_index is None:
        print("  ERROR: 'report_date' or 'overall_daily_catch_index' missing from LLM data.")
        return False
    
    try:
        # The main de-duplication is handled in the main() function before this is called.
        # This function now assumes it's safe to insert.

        # 1. Insert summary record
        summary_record = {"report_date": report_date, "overall_daily_catch_index": overall_index}
        summary_insert_res = supabase_client.table("port_moller_daily_summaries").insert(summary_record).execute()
        if hasattr(summary_insert_res, 'error') and summary_insert_res.error:
            print(f"  ERROR: Failed to insert summary data for {report_date}: {summary_insert_res.error}")
            return False
        print(f"  SUCCESS: Inserted summary record for {report_date}.")

        # 2. Insert per-station records
        if stations_data:
            records_to_insert = [{"report_date": report_date, **s} for s in stations_data]
            station_insert_res = supabase_client.table("port_moller_catch_indices").insert(records_to_insert).execute()
            if hasattr(station_insert_res, 'error') and station_insert_res.error:
                print(f"  CRITICAL: Failed to insert station data for {report_date} after summary was inserted: {station_insert_res.error}")
                # Consider adding logic here to delete the summary record to allow a re-run.
                return False
            print(f"  SUCCESS: Inserted {len(station_insert_res.data)} station records.")
        return True
    except Exception as e:
        print(f"  ERROR: Unexpected error during Supabase storage for {report_date}: {e}")
        return False

def main():
    """Main function to orchestrate the web scraping and data processing."""
    start_time = datetime.now()
    print(f"Starting Port Moller Catch Index Web Scraper at {start_time.isoformat()}...")

    if not all([openai_client, supabase_client]):
        print("CRITICAL: A client failed to initialize. Aborting.")
        return

    llm_system_prompt = load_llm_prompt()
    if not llm_system_prompt:
        print("CRITICAL: Failed to load LLM system prompt. Aborting.")
        return
    print("INFO: LLM System prompt loaded.")

    # 1. Get existing report dates from DB to avoid re-processing
    try:
        res = supabase_client.table("port_moller_daily_summaries").select("report_date").execute()
        existing_dates = {datetime.strptime(row['report_date'], '%Y-%m-%d').date() for row in res.data}
        print(f"INFO: Found {len(existing_dates)} existing report dates in the database.")
    except Exception as e:
        print(f"CRITICAL: Could not fetch existing report dates from Supabase: {e}. Aborting.")
        return

    # 2. Scrape PDF info from the website
    pdf_infos_to_process = get_catch_update_pdf_infos(BBSRI_URL)
    if not pdf_infos_to_process:
        print("INFO: No new PDFs found to process on the website.")
        return
    
    new_reports = [info for info in pdf_infos_to_process if info[2] not in existing_dates]
    if not new_reports:
        print("INFO: All found PDFs have already been processed. Nothing new to do.")
        return
    
    print(f"INFO: Found {len(new_reports)} new reports to process.")
    
    # 3. Process each new report
    for link_text, pdf_url, report_date in new_reports:
        print(f"\n--- Processing new report: '{link_text}' ({report_date}) ---")
        
        local_pdf_path = download_pdf(pdf_url, DOWNLOADED_PDFS_DIR)
        if not local_pdf_path: continue

        pdf_text = extract_text_from_pdf(local_pdf_path)
        if not pdf_text:
            try: os.remove(local_pdf_path)
            except OSError: pass
            continue
        
        llm_data = process_pdf_with_llm(pdf_text, os.path.basename(local_pdf_path), llm_system_prompt)
        
        if llm_data:
            if store_index_data_in_supabase(llm_data):
                print(f"  SUCCESS: Data for {report_date} stored successfully.")
            else:
                print(f"  ERROR: Failed to store data for {report_date} in Supabase.")
        else:
            print(f"  ERROR: Failed to get structured data from LLM for {os.path.basename(local_pdf_path)}.")
        
        # Cleanup the downloaded file
        try:
            os.remove(local_pdf_path)
            print(f"  INFO: Cleaned up local file: {local_pdf_path}")
        except OSError as e:
            print(f"  WARN: Failed to delete local PDF {local_pdf_path}: {e}")

    print(f"\n--- Processing Summary ---")
    print(f"Finished at: {(datetime.now()).isoformat()}")
    print(f"Time taken: {datetime.now() - start_time}")

if __name__ == "__main__":
    main() 