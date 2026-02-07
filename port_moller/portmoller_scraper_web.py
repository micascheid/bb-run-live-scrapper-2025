#!/usr/bin/env python3

"""
Script to scrape Port Moller Test Fishery announcements, parse them, and (eventually) upload to Supabase.
Uses OpenAI's GPT-4o model.
"""

import os
import json # For parsing LLM response
import glob # For listing PDF files
from datetime import datetime, date as date_type
import re # For parsing date ranges
import requests # For fetching web content and PDFs
from bs4 import BeautifulSoup # For parsing HTML
from urllib.parse import urljoin # For constructing absolute URLs

import fitz  # PyMuPDF
from supabase import create_client, Client # Now used
from dotenv import load_dotenv
import openai

# Load environment variables
load_dotenv()

# Supabase credentials
SUPABASE_URL = os.getenv("SUPABASE_URL")
SUPABASE_KEY = os.getenv("SUPABASE_KEY")
OPENAI_API_KEY = os.getenv("OPENAI_API_KEY")

# Validate environment variables
if not OPENAI_API_KEY:
    raise ValueError("Missing OPENAI_API_KEY in .env file")
if not SUPABASE_URL or not SUPABASE_KEY:
    raise ValueError("Missing Supabase credentials in .env file") # Added Supabase checks

# Initialize OpenAI client
try:
    openai_client = openai.OpenAI(api_key=OPENAI_API_KEY)
    print("DEBUG: OpenAI client initialized.")
except Exception as e:
    print(f"ERROR: Failed to initialize OpenAI client: {e}")
    openai_client = None

# Initialize Supabase client
try:
    supabase_client: Client = create_client(SUPABASE_URL, SUPABASE_KEY)
    print("DEBUG: Supabase client initialized.")
except Exception as e:
    print(f"ERROR: Failed to initialize Supabase client: {e}")
    supabase_client = None

LLM_OUTPUTS_DIR = "llm_outputs_portmoller" # New output directory
# PORTMOLLER_PDFS_DIR = "Portmoller" # PDF source directory - will be replaced by dynamic downloads
DOWNLOADED_PORTMOLLER_PDFS_DIR = "downloaded_portmoller_pdfs" # Directory for downloaded Port Moller PDFs
ADFG_URL = "https://www.adfg.alaska.gov/index.cfm?adfg=commercialbyareabristolbay.salmon" # Same URL as announcements

def get_pm_pdf_links_from_url(page_url: str) -> list[tuple[str, str]]:
    """Fetches Port Moller PDF links from the ADF&G announcements page."""
    print(f"INFO: Scraping Port Moller PDF links from {page_url}")
    pdf_links = []
    try:
        headers = {
            'User-Agent': 'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/91.0.4472.114 Safari/537.36'
        }
        response = requests.get(page_url, headers=headers, timeout=15)
        response.raise_for_status()
        soup = BeautifulSoup(response.content, "html.parser")
        cutoff_date = datetime(2023, 1, 1).date() # Define a reasonable cutoff date for Port Moller reports, adjust as needed

        news_list_ul = soup.find("ul", id="newsList")
        if news_list_ul:
            print("DEBUG: Found <ul id='newsList'>. Searching for Port Moller links within...")
            for li_tag in news_list_ul.find_all("li"):
                # Corrected regex to find PDF links
                a_tag = li_tag.find("a", href=re.compile(r"\.pdf$", re.IGNORECASE))
                if a_tag:
                    link_text = a_tag.get_text(strip=True)
                    
                    # Keywords to identify Port Moller summaries
                    pm_keywords = [
                        "Port Moller Sockeye Salmon Stock Composition Summary",
                        "Port Moller Test Fishery",
                        "PMTF Update" # Adding a common abbreviation
                    ]

                    # First, check if it's a link we are interested in.
                    if any(keyword in link_text for keyword in pm_keywords):
                        href = a_tag.get("href")
                        if not href:
                            continue

                        # Now, try to get the date for filtering.
                        li_text = li_tag.get_text(strip=True)
                        # Corrected regex for date matching
                        date_match = re.search(r'(\d{1,2}/\d{1,2}/\d{2})$', li_text)
                        
                        link_date = None
                        if date_match:
                            try:
                                link_date_str = date_match.group(1)
                                link_date = datetime.strptime(link_date_str, "%m/%d/%y").date()
                            except ValueError:
                                print(f"  WARN: Could not parse date '{link_date_str}' for link '{link_text}'. Skipping date filter for this link.")
                        else:
                            print(f"  WARN: No date found in expected format for link '{link_text}'. Skipping date filter for this link.")
                        
                        # Apply date filter if a date was found
                        if link_date and link_date < cutoff_date:
                            print(f"  Skipping old Port Moller link (date {link_date}): '{link_text}'")
                            continue
                        
                        absolute_url = urljoin(page_url, href)
                        pdf_links.append((link_text, absolute_url))
                        print(f"  Found potential Port Moller report (date: {link_date or 'Unknown'}): '{link_text}' -> {absolute_url}")
        else:
            print("ERROR: Could not find <ul id='newsList'>. The page structure might have changed or not loaded as expected.")
            # Fallback (less reliable for Port Moller if structure changes significantly)
            print("DEBUG: Falling back to broader search for <a> tags for Port Moller links (date filtering will not apply here without further changes).")
            # Corrected regex to find PDF links
            for a_tag in soup.find_all("a", href=re.compile(r"\.pdf$", re.IGNORECASE)):
                link_text = a_tag.get_text(strip=True)
                href = a_tag.get("href")
                if href:
                    absolute_url = urljoin(page_url, href)
                    pm_keywords = ["Port Moller Sockeye Salmon Stock Composition Summary", "Port Moller Test Fishery", "PMTF Update"]
                    if any(keyword in link_text for keyword in pm_keywords):
                        pdf_links.append((link_text, absolute_url))
                        print(f"  Found (fallback, no date filter): '{link_text}' -> {absolute_url}")

        print(f"INFO: Found {len(pdf_links)} potential Port Moller PDF links after filtering.")
        return pdf_links
    except requests.RequestException as e:
        print(f"ERROR: Failed to fetch page {page_url}: {e}")
        return []
    except Exception as e:
        print(f"ERROR: An unexpected error occurred while scraping Port Moller PDF links: {e}")
        return []

def download_pdf(pdf_url: str, save_dir: str) -> str | None:
    """Downloads a PDF from a URL and saves it locally."""
    if not os.path.exists(save_dir):
        os.makedirs(save_dir)
        print(f"INFO: Created directory {save_dir}")
    
    pdf_filename = os.path.join(save_dir, pdf_url.split("/")[-1])
    
    try:
        print(f"  DEBUG: Downloading {pdf_url} to {pdf_filename}...")
        headers = {
            'User-Agent': 'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/91.0.4472.114 Safari/537.36'
        }
        response = requests.get(pdf_url, headers=headers, stream=True, timeout=30)
        response.raise_for_status()

        content_type = response.headers.get('content-type')
        if not content_type or 'application/pdf' not in content_type.lower():
            print(f"  ERROR: Expected PDF content-type, but got '{content_type}' from {pdf_url}. File may be an error page.")
            return None

        with open(pdf_filename, 'wb') as f:
            for chunk in response.iter_content(chunk_size=8192):
                if chunk:
                    f.write(chunk)
        print(f"  SUCCESS: Downloaded {pdf_filename}")
        return pdf_filename
    except requests.RequestException as e:
        print(f"  ERROR: Failed to download PDF {pdf_url}: {e}")
        return None
    except Exception as e:
        print(f"  ERROR: An unexpected error occurred while downloading {pdf_url}: {e}")
        return None

def extract_text_from_pdf(pdf_path: str) -> str:
    """Extract all text from a given PDF file."""
    print(f"  DEBUG: Attempting to extract text from: {os.path.basename(pdf_path)}")
    try:
        doc = fitz.open(pdf_path)
        text = ""
        for page_num in range(len(doc)):
            page = doc.load_page(page_num)
            text += page.get_text("text") 
        return text
    except Exception as e:
        print(f"  ERROR: Failed to extract text from {os.path.basename(pdf_path)} using PyMuPDF: {e}")
        return ""

def load_llm_prompt(prompt_file: str = "./port_moller/extract_portmoller.md") -> str:
    """Loads the LLM system prompt from a file."""
    try:
        with open(prompt_file, 'r') as f:
            prompt = f.read()
        return prompt
    except FileNotFoundError:
        print(f"ERROR: LLM prompt file {prompt_file} not found.")
        return ""
    except Exception as e:
        print(f"ERROR: Could not read LLM prompt file {prompt_file}: {e}")
        return ""

def process_pdf_with_llm(pdf_text: str, pdf_filename: str, system_prompt: str) -> dict | None:
    """Send PDF text to OpenAI LLM for parsing and structuring."""
    if not openai_client:
        print("  ERROR: OpenAI client not initialized. Cannot process with LLM.")
        return None
    if not system_prompt:
        print("  ERROR: LLM system prompt is empty. Cannot process with LLM.")
        return None
    
    try:
        completion = openai_client.chat.completions.create(
            model="gpt-4o", 
            response_format={ "type": "json_object" },
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": f"Here is the content of the PDF file named '{pdf_filename}':\n\n{pdf_text}"}
            ],
            max_tokens=2048 # Adjusted max_tokens, Port Moller data might be less verbose than full announcements
        )
        response_text = completion.choices[0].message.content
        final_json_string = response_text.strip()
        if final_json_string:
            try:
                parsed_json = json.loads(final_json_string)
                return parsed_json
            except json.JSONDecodeError as e:
                print(f"  ERROR: JSONDecodeError for {pdf_filename}: {e}")
                print(f"    LLM Response that failed parsing: {final_json_string[:500]}...")
                return None
        else:
            print(f"  ERROR: LLM response was empty for {pdf_filename}.")
            return None
    except Exception as e:
        print(f"  ERROR: OpenAI API call failed for {pdf_filename}: {e}")
        return None

def store_llm_output_to_file(llm_data: dict, pdf_filename: str):
    """Saves the LLM's JSON output to a file."""
    if not os.path.exists(LLM_OUTPUTS_DIR):
        os.makedirs(LLM_OUTPUTS_DIR)
        print(f"INFO: Created directory: {LLM_OUTPUTS_DIR}")

    base_filename = os.path.splitext(pdf_filename)[0]
    output_filepath = os.path.join(LLM_OUTPUTS_DIR, f"{base_filename}.json")

    try:
        with open(output_filepath, 'w') as f:
            json.dump(llm_data, f, indent=2)
        print(f"  INFO: Successfully saved LLM output to {output_filepath}")
        return True
    except Exception as e:
        print(f"  ERROR: Failed to save LLM output for {pdf_filename} to {output_filepath}: {e}")
        return False

def parse_pm_date_from_time_period(time_period_str: str) -> date_type | None:
    """Extracts the start date from a Port Moller time period string like 'June 14-16, 2023'."""
    if not time_period_str: return None
    # Attempt to parse formats like "Month Day–Day, Year" or "Month Day, Year"
    # Example: "June 14–16, 2023" -> take June 14, 2023
    # Example: "July 1-2, 2023" -> take July 1, 2023
    # Example: "June 30, 2023" (if it's a single day report)
    try:
        match = re.search(r"([A-Za-z]+)\s*(\d{1,2})(?:[-–—]\d{1,2})?,\s*(\d{4})", time_period_str)
        if match:
            month_str, day_str, year_str = match.groups()
            # Construct date string for the start of the period
            date_str_to_parse = f"{month_str} {day_str} {year_str}"
            dt_obj = datetime.strptime(date_str_to_parse, "%B %d %Y")
            return dt_obj.date()
        else: # Try a simpler format if the first regex fails, e.g. "July 3, 2023"
             match_simple = re.search(r"([A-Za-z]+)\s*(\d{1,2}),(\d{4})", time_period_str)
             if match_simple:
                month_str, day_str, year_str = match_simple.groups()
                date_str_to_parse = f"{month_str} {day_str} {year_str}"
                dt_obj = datetime.strptime(date_str_to_parse, "%B %d %Y")
                return dt_obj.date()
    except Exception as e:
        print(f"  WARN: Could not parse date from time_period_str '{time_period_str}': {e}")
    return None

def store_portmoller_data_in_supabase(llm_data: dict, local_pdf_filename: str, full_pdf_text: str, pdf_url_on_web: str | None = None) -> bool:
    if not supabase_client or not openai_client:
        print("  ERROR: Supabase or OpenAI client not initialized. Cannot store Port Moller data.")
        return False

    print(f"  INFO: Attempting to store Port Moller data for {local_pdf_filename} (URL: {pdf_url_on_web or 'N/A'}) in Supabase...")

    try:
        test_fishery_time_period = llm_data.get("test_fishery_time_period")
        fish_counts_data = llm_data.get("fish_counts", {})
        stock_composition_data = llm_data.get("stock_composition", [])
        stations_data = llm_data.get("stations") # Extract stations

        if not test_fishery_time_period:
            print(f"  ERROR: 'test_fishery_time_period' is missing in LLM data for {local_pdf_filename}. Cannot proceed.")
            return False

        report_id = None
        pm_report_id = None
        current_pdf_path = os.path.join(DOWNLOADED_PORTMOLLER_PDFS_DIR, local_pdf_filename) # Use new download dir

        # Primary check: Query for existing port_moller_reports entry based on test_fishery_time_period
        query_pmr = supabase_client.table("port_moller_reports") \
            .select("id, report_id") \
            .eq("test_fishery_time_period", test_fishery_time_period)
        
        existing_pmr_response = query_pmr.execute()

        if existing_pmr_response is None:
            print(f"  CRITICAL ERROR: Supabase query for existing port_moller_report returned None. PDF: {local_pdf_filename}")
            return False
        if hasattr(existing_pmr_response, 'error') and existing_pmr_response.error:
            print(f"  ERROR querying existing port_moller_reports by time period: {existing_pmr_response.error}")
            return False

        if existing_pmr_response.data and len(existing_pmr_response.data) > 0: # Existing port_moller_reports entry found
            pm_report_id = existing_pmr_response.data[0]['id']
            report_id = existing_pmr_response.data[0]['report_id']
            print(f"  INFO: Existing port_moller_reports entry found (ID: {pm_report_id}, linked to fishing_report_id: {report_id}) for time period '{test_fishery_time_period}'.")

            # Update the associated fishing_reports record
            if report_id:
                print(f"  INFO: Updating associated fishing_reports entry (ID: {report_id}).")
                update_fr_data = {
                    "pdf_text": full_pdf_text, 
                    "raw_pdf_path": current_pdf_path, 
                    "updated_at": datetime.now().isoformat()
                }
                if pdf_url_on_web: # Store web URL if available
                    update_fr_data["pdf_url"] = pdf_url_on_web

                fr_update_resp = supabase_client.table("fishing_reports").update(update_fr_data).eq("id", report_id).execute()
                if hasattr(fr_update_resp, 'error') and fr_update_resp.error:
                    print(f"  WARN: Failed to update associated fishing_report ID {report_id}: {fr_update_resp.error}")
                else:
                    print(f"  SUCCESS: Updated associated fishing_report ID {report_id}.")

            else:
                print(f"  WARN: Existing port_moller_report (ID: {pm_report_id}) found but has no linked report_id. Cannot update fishing_report.")

            print(f"  INFO: Deleting related counts & stock for port_moller_report_id {pm_report_id} and re-inserting.")
            supabase_client.table("port_moller_fish_counts").delete().eq("port_moller_report_id", pm_report_id).execute() # Add error checks if needed
            supabase_client.table("port_moller_stock_composition").delete().eq("port_moller_report_id", pm_report_id).execute() # Add error checks if needed
            
            # Update existing port_moller_reports (e.g., updated_at)
            pm_update_data = {
                "updated_at": datetime.now().isoformat(),
                "stations": stations_data # Add stations to update
            }
            pm_update_resp = supabase_client.table("port_moller_reports").update(pm_update_data).eq("id", pm_report_id).execute()
            if hasattr(pm_update_resp, 'error') and pm_update_resp.error:
                 print(f"  WARN: Failed to update existing port_moller_report ID {pm_report_id}: {pm_update_resp.error}")

        else: # No existing port_moller_reports entry for this time period, so create new fishing_report and port_moller_report
            print(f"  INFO: No existing port_moller_reports entry for time period '{test_fishery_time_period}'. Creating new fishing_report and port_moller_report.")
            
            # Create new fishing_reports entry
            report_date_issued = parse_pm_date_from_time_period(test_fishery_time_period)
            if not report_date_issued:
                print(f"  ERROR: Could not derive a valid date_issued from '{test_fishery_time_period}' for new report. PDF: {local_pdf_filename}.")
                return False
            
            report_time_issued_str = "12:00:00" 
            report_announcement_num = f"Port Moller {test_fishery_time_period}"

            report_insert_data = {
                "report_type": "port_moller",
                "announcement_number": report_announcement_num,
                "date_issued": str(report_date_issued),
                "time_issued": report_time_issued_str,
                "source_office": "Port Moller Test Fishery",
                "raw_pdf_path": current_pdf_path,
                "pdf_text": full_pdf_text
            }
            if pdf_url_on_web: # Store web URL if available
                report_insert_data["pdf_url"] = pdf_url_on_web
            
            new_report_res = supabase_client.table("fishing_reports").insert(report_insert_data).execute()
            
            if hasattr(new_report_res, 'error') and new_report_res.error:
                print(f"  ERROR: Failed to insert new Port Moller summary into fishing_reports: {new_report_res.error}")
                return False
            if not new_report_res.data or len(new_report_res.data) == 0 or not new_report_res.data[0].get('id'):
                print(f"  ERROR: Failed to insert new Port Moller summary into fishing_reports: No data or ID returned on insert.")
                return False
            report_id = new_report_res.data[0]['id']
            print(f"  SUCCESS: Inserted new Port Moller summary into fishing_reports with ID: {report_id}")

            # Create new port_moller_reports entry
            pm_report_insert_data = {
                "report_id": report_id,
                "test_fishery_time_period": test_fishery_time_period,
                "stations": stations_data # Add stations to insert
            }
            new_pm_report_res = supabase_client.table("port_moller_reports").insert(pm_report_insert_data).execute()
            if hasattr(new_pm_report_res, 'error') and new_pm_report_res.error:
                print(f"  ERROR: Failed to insert new entry into port_moller_reports: {new_pm_report_res.error}")
                return False
            if not new_pm_report_res.data or len(new_pm_report_res.data) == 0 or not new_pm_report_res.data[0].get('id'):
                print(f"  ERROR: Failed to insert new entry into port_moller_reports: No data or ID returned.")
                return False
            pm_report_id = new_pm_report_res.data[0]['id']
            print(f"  SUCCESS: Inserted new entry into port_moller_reports with ID: {pm_report_id}")

        if not pm_report_id:
             print(f"  CRITICAL ERROR: pm_report_id is not set after primary checks. Cannot proceed with child table insertions for {local_pdf_filename}")
             return False

        # Insert fish_counts
        if fish_counts_data:
            counts_insert_data = {
                "port_moller_report_id": pm_report_id,
                "sampled": fish_counts_data.get("sampled"),
                "analyzed": fish_counts_data.get("analyzed"),
                "adequate_data": fish_counts_data.get("adequate_data")
            }
            counts_res = supabase_client.table("port_moller_fish_counts").insert(counts_insert_data).execute()
            if hasattr(counts_res, 'error') and counts_res.error:
                print(f"  ERROR inserting fish counts for pm_report_id {pm_report_id}: {counts_res.error}")
            elif counts_res.data:
                print(f"  SUCCESS: Inserted fish counts for pm_report_id {pm_report_id}")
        
        # Insert stock_composition
        if stock_composition_data:
            for stock_item in stock_composition_data:
                ci = stock_item.get("confidence_interval", {})
                stock_insert_data = {
                    "port_moller_report_id": pm_report_id,
                    "reporting_group": stock_item.get("reporting_group"),
                    "estimate": stock_item.get("estimate"),
                    "confidence_interval_lower": ci.get("lower"),
                    "confidence_interval_upper": ci.get("upper")
                }
                stock_res = supabase_client.table("port_moller_stock_composition").insert(stock_insert_data).execute()
                if hasattr(stock_res, 'error') and stock_res.error:
                    print(f"  ERROR inserting stock comp for {stock_item.get('reporting_group')}: {stock_res.error}")
                elif stock_res.data:
                    print(f"  SUCCESS: Inserted stock comp for {stock_item.get('reporting_group')}")
        return True

    except Exception as e:
        print(f"  ERROR: Unexpected error storing Port Moller data for {local_pdf_filename}: {e}")
        import traceback
        traceback.print_exc()
        return False

def main():
    """Main function to orchestrate the Port Moller data extraction."""
    start_time = datetime.now()
    print(f"Starting Port Moller PDF processing at {start_time.isoformat()}...")

    if not openai_client or not supabase_client: # Check both clients
        print("CRITICAL: OpenAI or Supabase client failed to initialize. Aborting.")
        return

    llm_system_prompt = load_llm_prompt()
    if not llm_system_prompt:
        print(f"CRITICAL: Failed to load LLM system prompt ('extract_portmoller.md'). Aborting.")
        return
    print("INFO: Port Moller LLM System prompt loaded.")

    # Scrape PDF links from the web
    print(f"\n--- Step 1: Scraping Port Moller PDF links from {ADFG_URL} ---")
    scraped_pm_pdf_infos = get_pm_pdf_links_from_url(ADFG_URL) # List of (link_text, pdf_url)

    if not scraped_pm_pdf_infos:
        print("INFO: No new Port Moller PDF reports found on the website or failed to scrape. Exiting.")
        return

    total_files_to_process = len(scraped_pm_pdf_infos)
    print(f"INFO: Found {total_files_to_process} potential Port Moller PDF files to process from the web.")
    
    processed_successfully = 0
    failed_files = []

    for i, (link_text, pdf_url_on_web) in enumerate(scraped_pm_pdf_infos):
        print(f"\n--- Processing Web PDF {i+1}/{total_files_to_process}: '{link_text}' ({pdf_url_on_web}) ---")

        # Initial de-duplication check in fishing_reports by pdf_url (similar to announcement_scraper)
        # This helps avoid re-downloading and re-processing PDFs if they've already been logged via their URL.
        # The store_portmoller_data_in_supabase function will still do its own de-duplication based on test_fishery_time_period.
        try:
            print(f"  DEBUG: Initial check in 'fishing_reports' for pdf_url: {pdf_url_on_web}")
            existing_check_response = supabase_client.table("fishing_reports") \
                .select("id, report_type") \
                .eq("pdf_url", pdf_url_on_web) \
                .execute()
            
            if existing_check_response is None:
                print(f"  WARN: Initial check for PDF {pdf_url_on_web} in 'fishing_reports' returned a None response. Attempting to process.")
            elif hasattr(existing_check_response, 'error') and existing_check_response.error:
                print(f"  WARN: Could not verify if PDF {pdf_url_on_web} exists in 'fishing_reports' due to query error: {existing_check_response.error}. Attempting to process.")
            elif existing_check_response.data and len(existing_check_response.data) > 0:
                # Check if the existing report is indeed a 'port_moller' type. If not, it's a conflict or an error.
                # For now, if any record with this URL exists, we assume it's processed.
                # More sophisticated logic could be added if a URL could have multiple report_types over time (unlikely).
                print(f"  INFO: PDF URL {pdf_url_on_web} already processed (found in 'fishing_reports' with Report ID: {existing_check_response.data[0]['id']}). Skipping.")
                processed_successfully +=1 # Count as success as it's already done
                continue 
            else:
                print(f"  INFO: PDF URL {pdf_url_on_web} not found in 'fishing_reports'. Will proceed with download and processing.")
        except Exception as e_check:
            print(f"  WARN: Exception during initial check for PDF {pdf_url_on_web} in 'fishing_reports': {e_check}. Attempting to process.")

        # 1. Download the PDF
        print(f"  Downloading PDF from {pdf_url_on_web}...")
        local_pdf_path = download_pdf(pdf_url_on_web, DOWNLOADED_PORTMOLLER_PDFS_DIR)

        if not local_pdf_path:
            print(f"  ERROR: Failed to download {pdf_url_on_web}. Skipping.")
            failed_files.append(f"{pdf_url_on_web} (download failed)")
            continue
        
        local_pdf_filename = os.path.basename(local_pdf_path)

        # 2. Extract text from the downloaded PDF
        pdf_text_content = extract_text_from_pdf(local_pdf_path)
        if not pdf_text_content:
            print(f"  ERROR: Failed to get text content from {local_pdf_filename}. Skipping.")
            failed_files.append(f"{pdf_url_on_web} (text extraction failed)")
            if os.path.exists(local_pdf_path): # Clean up failed download
                try: os.remove(local_pdf_path)
                except OSError: pass
            continue

        # 3. Process PDF text with LLM
        llm_structured_data = process_pdf_with_llm(pdf_text_content, local_pdf_filename, llm_system_prompt)

        if llm_structured_data:
            # 4. Store LLM output to a local file (optional, but good for debugging)
            store_llm_output_to_file(llm_structured_data, local_pdf_filename)
            
            # 5. Store data in Supabase, passing the web URL
            if store_portmoller_data_in_supabase(llm_structured_data, local_pdf_filename, pdf_text_content, pdf_url_on_web):
                processed_successfully += 1
                print(f"  SUCCESS: Data for {pdf_url_on_web} stored/updated in Supabase.")
                try:
                    os.remove(local_pdf_path) # Attempt to delete the local PDF
                    print(f"  INFO: Successfully deleted local PDF: {local_pdf_path}")
                except OSError as e_remove:
                    print(f"  WARN: Failed to delete local PDF {local_pdf_path}: {e_remove}")
            else:
                failed_files.append(f"{pdf_url_on_web} (Supabase storage failed)")
        else:
            print(f"  ERROR: Failed to get structured data from LLM for {local_pdf_filename}. Skipping file save.")
            failed_files.append(f"{pdf_url_on_web} (LLM processing failed or returned no data)")
            if os.path.exists(local_pdf_path): # Clean up failed download
                try: os.remove(local_pdf_path)
                except OSError: pass
    
    end_time = datetime.now()
    print(f"\n--- Processing Summary ---")
    print(f"Finished processing at {end_time.isoformat()}.")
    print(f"Total time taken: {end_time - start_time}")
    print(f"Total Port Moller PDF files found on web: {total_files_to_process}")
    print(f"Successfully processed (or found existing) and stored data for: {processed_successfully} files.")
    if failed_files:
        print(f"Failed to process/store for {len(failed_files)} files:")
        for f_name in failed_files:
            print(f"  - {f_name}")
    else:
        if processed_successfully == total_files_to_process:
             print("All found Port Moller PDF files processed and data stored/updated successfully.")

if __name__ == "__main__":
    main() 