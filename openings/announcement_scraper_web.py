#!/usr/bin/env python3

"""
Script to scrape ADF&G announcements, parse them, and upload to Supabase.
Uses OpenAI's GPT-4o model.
"""

import os
import re
import json # For parsing LLM response
import glob # For listing PDF files
from datetime import datetime
import requests # For fetching web content and PDFs
from bs4 import BeautifulSoup # For parsing HTML
from urllib.parse import urljoin # For constructing absolute URLs

import fitz  # PyMuPDF
from supabase import create_client, Client
from dotenv import load_dotenv
import openai # Changed from anthropic

# Load environment variables
load_dotenv()

# Supabase credentials
SUPABASE_URL = os.getenv("SUPABASE_URL")
SUPABASE_KEY = os.getenv("SUPABASE_KEY")
OPENAI_API_KEY = os.getenv("OPENAI_API_KEY") # Changed from ANTHROPIC_API_KEY

# Validate environment variables
if not SUPABASE_URL or not SUPABASE_KEY:
    raise ValueError("Missing Supabase credentials in .env file")
if not OPENAI_API_KEY:
    raise ValueError("Missing OPENAI_API_KEY in .env file") # Changed

# Initialize Supabase client (will be used later, good to check early)
try:
    supabase_client: Client = create_client(SUPABASE_URL, SUPABASE_KEY)
    print("DEBUG: Supabase client initialized.")
except Exception as e:
    print(f"ERROR: Failed to initialize Supabase client: {e}")
    supabase_client = None 

# Initialize OpenAI client
try:
    openai_client = openai.OpenAI(api_key=OPENAI_API_KEY) # Changed
    print("DEBUG: OpenAI client initialized.")
except Exception as e:
    print(f"ERROR: Failed to initialize OpenAI client: {e}") # Changed
    openai_client = None

LLM_OUTPUTS_DIR = "llm_outputs"
DOWNLOADED_PDFS_DIR = "downloaded_announcements" # Directory for downloaded PDFs
ADFG_URL = "https://www.adfg.alaska.gov/index.cfm?adfg=commercialbyareabristolbay.salmon"

def get_pdf_links_from_url(page_url: str) -> list[tuple[str, str]]:
    """Fetches PDF links from the ADF&G announcements page, excluding Port Moller summaries."""
    print(f"INFO: Scraping PDF links from {page_url}")
    pdf_links = []
    try:
        headers = {
            'User-Agent': 'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/91.0.4472.114 Safari/537.36'
        }
        response = requests.get(page_url, headers=headers, timeout=15)
        response.raise_for_status() # Raise an exception for HTTP errors
        
        # DEBUG: Print a snippet of the fetched HTML to see what the script sees
        print(f"DEBUG: Fetched HTML snippet (first 1000 chars):\n{response.text[:1000]}\n---")

        soup = BeautifulSoup(response.content, "html.parser")
        cutoff_date = datetime(2025, 5, 30).date() # Define the cutoff date
        
        news_list_ul = soup.find("ul", id="newsList")
        
        if news_list_ul:
            print("DEBUG: Found <ul id='newsList'>. Searching for links within...")
            # Iterate over list items (li) instead of directly over a_tags to get context for dates
            for li_tag in news_list_ul.find_all("li"):
                a_tag = li_tag.find("a", href=re.compile(r"\.pdf$", re.IGNORECASE))
                if a_tag:
                    link_text = a_tag.get_text(strip=True)
                    href = a_tag.get("href")
                    
                    # Try to extract date from the li_tag's text content
                    li_text = li_tag.get_text(strip=True)
                    date_match = re.search(r'(\d{1,2}/\d{1,2}/\d{2})$', li_text) # Matches M/D/YY at the end of the string
                    
                    link_date = None
                    if date_match:
                        try:
                            link_date_str = date_match.group(1)
                            # Handle two-digit year, assuming 20xx
                            link_date = datetime.strptime(link_date_str, "%m/%d/%y").date()
                        except ValueError:
                            print(f"  WARN: Could not parse date '{link_date_str}' for link '{link_text}'. Skipping date filter for this link.")
                    else:
                        print(f"  WARN: No date found in expected format for link '{link_text}'. Skipping date filter for this link.")

                    if href:
                        if link_date and link_date < cutoff_date:
                            print(f"  Skipping old link (date {link_date}): '{link_text}'")
                            continue # Skip if before cutoff date
                        
                        absolute_url = urljoin(page_url, href)
                        if "Port Moller Sockeye Salmon Stock Composition Summary" not in link_text and \
                           "Port Moller Test Fishery" not in link_text:
                            pdf_links.append((link_text, absolute_url))
                            print(f"  Found potential announcement (date: {link_date or 'Unknown'}): '{link_text}' -> {absolute_url}")
                        else:
                            print(f"  Skipping Port Moller link: '{link_text}'")
        else:
            print("ERROR: Could not find <ul id='newsList'>. The page structure might have changed or not loaded as expected.")
            # Fallback logic (will not have date filtering unless modified similarly)
            print("DEBUG: Falling back to broader search for <a> tags (date filtering will not apply here without further changes).")
            for a_tag in soup.find_all("a", href=re.compile(r"\.pdf$", re.IGNORECASE)):
                link_text = a_tag.get_text(strip=True)
                href = a_tag.get("href")
                if href:
                    absolute_url = urljoin(page_url, href)
                    # Date filtering is not applied in this fallback currently
                    if "Port Moller Sockeye Salmon Stock Composition Summary" not in link_text and \
                       "Port Moller Test Fishery" not in link_text:
                        pdf_links.append((link_text, absolute_url))
                        print(f"  Found (fallback, no date filter): '{link_text}' -> {absolute_url}")
                    else:
                        print(f"  Skipping Port Moller link (fallback): '{link_text}'")

        print(f"INFO: Found {len(pdf_links)} potential announcement PDF links after filtering.")
        return pdf_links
    except requests.RequestException as e:
        print(f"ERROR: Failed to fetch page {page_url}: {e}")
        return []
    except Exception as e:
        print(f"ERROR: An unexpected error occurred while scraping PDF links: {e}")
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
        response.raise_for_status() # Check for HTTP errors first

        content_type = response.headers.get('content-type')
        if not content_type or 'application/pdf' not in content_type.lower():
            print(f"  ERROR: Expected PDF content-type, but got '{content_type}' from {pdf_url}. File may be an error page.")
            # Optionally, save the response content to a .txt file for inspection
            # with open(pdf_filename + ".error.html", 'wb') as f_err:
            #     f_err.write(response.content) # response.content if not streaming, or iterate if stream=True was for partial read
            return None

        with open(pdf_filename, 'wb') as f:
            for chunk in response.iter_content(chunk_size=8192):
                if chunk: # filter out keep-alive new chunks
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
        # print(f"  DEBUG: Extracted {len(text)} characters from {os.path.basename(pdf_path)}")
        return text
    except Exception as e:
        print(f"  ERROR: Failed to extract text from {os.path.basename(pdf_path)} using PyMuPDF: {e}")
        return ""

def load_llm_prompt(prompt_file: str = "./openings/extract_announcement.md") -> str:
    """Loads the LLM system prompt from a file."""
    try:
        with open(prompt_file, 'r') as f:
            prompt = f.read()
        # print("DEBUG: Loaded LLM prompt from {prompt_file}")
        return prompt
    except FileNotFoundError:
        print(f"ERROR: LLM prompt file {prompt_file} not found.")
        return ""
    except Exception as e:
        print(f"ERROR: Could not read LLM prompt file {prompt_file}: {e}")
        return ""

def process_pdf_with_llm(pdf_text: str, pdf_filename: str, system_prompt: str) -> list | dict | None:
    """
    Send PDF text to OpenAI LLM for parsing and structuring.
    """
    if not openai_client:
        print("  ERROR: OpenAI client not initialized. Cannot process with LLM.") # Changed
        return None
    if not system_prompt:
        print("  ERROR: LLM system prompt is empty. Cannot process with LLM.")
        return None

    # print(f"  DEBUG: Sending text from {pdf_filename} (length: {len(pdf_text)}) to OpenAI LLM...")
    
    try:
        # OpenAI API uses a different message structure
        completion = openai_client.chat.completions.create(
            model="gpt-4o", 
            response_format={ "type": "json_object" }, # Enable JSON mode
            messages=[
                {"role": "system", "content": system_prompt},
                {
                    "role": "user", 
                    "content": f"Here is the content of the PDF file named '{pdf_filename}':\n\n{pdf_text}"
                }
            ],
            max_tokens=4000 # Adjust as needed
        )
        
        response_text = completion.choices[0].message.content
        
        # With JSON mode, the response_text should be the JSON string directly.
        # The complex regex/find logic can be simplified or removed if JSON mode is reliable.
        # However, keeping a simple strip() might be useful if there are any leading/trailing whitespaces.
        # For now, let's assume it is direct JSON, but keep the try-except for safety.
        
        final_json_string = response_text.strip()
        # print(f"  DEBUG: Raw response from LLM (JSON mode expected): {final_json_string[:200]}...")

        if final_json_string:
            try:
                parsed_json = json.loads(final_json_string)
                return parsed_json
            except json.JSONDecodeError as e:
                print(f"  ERROR: JSONDecodeError for {pdf_filename} (even with JSON mode): {e}")
                print(f"    LLM Response that failed parsing: {final_json_string[:500]}...")
                return None
        else:
            print(f"  ERROR: LLM response was empty for {pdf_filename} (JSON mode).")
            return None
        
    except json.JSONDecodeError as e: # This outer except might be redundant if the inner one catches all json.loads errors
        print(f"  ERROR: Failed to parse JSON from LLM response for {pdf_filename}: {e}")
        print(f"    LLM Response that failed parsing (outer try-except): {response_text[:500]}...")
        return None
    except Exception as e:
        print(f"  ERROR: OpenAI API call failed for {pdf_filename}: {e}") # Changed
        return None


def store_llm_output_to_file(llm_data: list | dict, pdf_filename: str):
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

def store_data_in_supabase(llm_data: dict, local_pdf_filename: str, pdf_text_content: str, pdf_url_on_web: str):
    """Stores the structured data from the LLM into Supabase tables, using pdf_url_on_web for de-duplication."""
    if not supabase_client:
        print("  ERROR: Supabase client not initialized. Cannot store data.")
        return False

    print(f"  INFO: Attempting to store data for {local_pdf_filename} (URL: {pdf_url_on_web}) in Supabase...")

    try:
        report_details = llm_data.get("report_details")
        if not report_details:
            print(f"  ERROR: 'report_details' not found in LLM output for {local_pdf_filename}. Cannot proceed.")
            return False

        date_issued_str = report_details.get("date_issued")
        time_issued_str = report_details.get("time_issued")
        llm_announcement_number = report_details.get("announcement_number_raw")
        llm_source_office = report_details.get("source_office")

        parsed_report_date = None
        parsed_report_time = None

        if not date_issued_str or not time_issued_str:
            print(f"  ERROR: date_issued or time_issued missing in report_details for {local_pdf_filename}. These are still important for record details.")
            # Decide if this is a fatal error for the record or if we can proceed with nulls / defaults
            # For now, let's try to proceed if possible, but pdf_url is primary for de-duplication
        else:
            try:
                parsed_report_date = datetime.fromisoformat(date_issued_str).date()
                if '+' in time_issued_str or time_issued_str.count('-') > 1 or time_issued_str.endswith('Z'):
                    full_datetime_str = f"{date_issued_str}T{time_issued_str.replace('Z', '+00:00')}"
                    dt_obj_with_tz = datetime.fromisoformat(full_datetime_str)
                    parsed_report_time = dt_obj_with_tz.time() 
                else:
                    parsed_report_time = datetime.strptime(time_issued_str, "%H:%M:%S").time()
            except ValueError as e:
                print(f"  WARN: Could not parse date_issued '{date_issued_str}' or time_issued '{time_issued_str}': {e}. Proceeding with caution.")

        report_id = None
        local_full_pdf_path = os.path.join(DOWNLOADED_PDFS_DIR, local_pdf_filename)

        # De-duplication Check based on pdf_url_on_web
        print(f"  DEBUG: Checking for existing report in 'fishing_reports' with pdf_url: {pdf_url_on_web}")
        existing_report_query_response = supabase_client.table("fishing_reports") \
            .select("id, date_issued, time_issued, announcement_number, source_office") \
            .eq("pdf_url", pdf_url_on_web) \
            .execute() # Changed from maybe_single()

        if existing_report_query_response is None:
            print(f"  CRITICAL ERROR: Supabase query for existing report by pdf_url returned None object. PDF: {local_pdf_filename}")
            return False
        if hasattr(existing_report_query_response, 'error') and existing_report_query_response.error:
            print(f"  ERROR: Supabase query for existing report by pdf_url failed: {existing_report_query_response.error}")
            return False

        # existing_report_query_response.data will be a list
        if existing_report_query_response.data and len(existing_report_query_response.data) > 0:
            existing_report_data = existing_report_query_response.data[0] # Take the first if multiple (should be unique by URL)
            report_id = existing_report_data['id']
            print(f"  INFO: Existing report found in 'fishing_reports' with ID: {report_id} based on URL: {pdf_url_on_web}.")
            print(f"         Updating existing district content and report metadata (like pdf_text, raw_pdf_path).")
            
            delete_content_response = supabase_client.table("district_announcement_content").delete().eq("report_id", report_id).execute()
            if hasattr(delete_content_response, 'error') and delete_content_response.error:
                print(f"  WARN: Issue deleting old district content for report ID {report_id}: {delete_content_response.error}")

            update_report_data = {
                "raw_pdf_path": local_full_pdf_path, # Update local path if re-downloaded
                "pdf_text": pdf_text_content,
                "announcement_number": llm_announcement_number,
                "source_office": llm_source_office,
                "updated_at": datetime.now().isoformat() # Update timestamp
            }
            if parsed_report_date:
                update_report_data["date_issued"] = str(parsed_report_date)
            if parsed_report_time:
                 update_report_data["time_issued"] = str(parsed_report_time)
            
            update_response = supabase_client.table("fishing_reports").update(update_report_data).eq("id", report_id).execute()
            if hasattr(update_response, 'error') and update_response.error:
                 print(f"  WARN: Failed to update metadata for existing report ID {report_id}: {update_response.error}")
        else:
            print(f"  INFO: No existing report found for URL {pdf_url_on_web}. Inserting new report for {local_pdf_filename}.")
            report_insert_data = {
                "report_type": "announcement",
                "pdf_url": pdf_url_on_web, # Store the web URL
                "announcement_number": llm_announcement_number,
                "source_office": llm_source_office,
                "raw_pdf_path": local_full_pdf_path, # Store local download path
                "pdf_text": pdf_text_content
            }
            if parsed_report_date:
                report_insert_data["date_issued"] = str(parsed_report_date)
            else: # date_issued is NOT NULL, handle missing critical data
                print(f"  ERROR: date_issued is missing and could not be parsed for {local_pdf_filename}. Cannot insert new report without it.")
                return False
            if parsed_report_time:
                report_insert_data["time_issued"] = str(parsed_report_time)
            else: # time_issued is NOT NULL, handle missing critical data
                print(f"  ERROR: time_issued is missing and could not be parsed for {local_pdf_filename}. Cannot insert new report without it.")
                return False

            report_response = supabase_client.table("fishing_reports").insert(report_insert_data).execute()
            if hasattr(report_response, 'error') and report_response.error:
                print(f"  ERROR: Failed to insert new record into fishing_reports for {local_pdf_filename}: {report_response.error}")
                return False
            if not report_response.data or not report_response.data[0].get('id'):
                print(f"  ERROR: Failed to insert new record into fishing_reports for {local_pdf_filename}: No data or ID missing in response.")
                return False
            report_id = report_response.data[0]['id']
            print(f"  SUCCESS: Inserted new record into fishing_reports with ID: {report_id}")

        # Proceed to insert/re-insert district_announcement_content
        district_texts = llm_data.get("district_texts")
        if not district_texts:
            print(f"  WARN: 'district_texts' not found or empty in LLM output for {local_pdf_filename}.")
            return True if report_id else False

        all_district_inserts_successful = True
        for district_name_llm, specific_text in district_texts.items():
            if not district_name_llm or not specific_text:
                print(f"  WARN: Skipping district with no name or no text: '{district_name_llm}'.")
                continue

            dist_query_response = supabase_client.table("districts").select("id").eq("name", district_name_llm).maybe_single().execute()

            if dist_query_response is None:
                print(f"  CRITICAL ERROR: Supabase query for district '{district_name_llm}' returned None directly. Skipping this district.")
                all_district_inserts_successful = False
                continue

            if hasattr(dist_query_response, 'error') and dist_query_response.error:
                print(f"  ERROR: Supabase query failed for district '{district_name_llm}': {dist_query_response.error}")
                all_district_inserts_successful = False
                continue
            
            if not dist_query_response.data:
                print(f"  INFO: District '{district_name_llm}' not found in DB (query successful, no data). This might be expected if the district isn't in the master list. Skipping text insertion.")
                all_district_inserts_successful = False # Keep as False if LLM districts must exist in DB
                continue
            district_id_db = dist_query_response.data['id']

            content_insert_data = {
                "report_id": report_id,
                "district_id": district_id_db,
                "district_specific_text": specific_text
            }
            content_response = supabase_client.table("district_announcement_content").insert(content_insert_data).execute()
            if not content_response.data:
                error_info = content_response.error if hasattr(content_response, 'error') and content_response.error else "No data returned"
                print(f"  ERROR: Failed to insert/update district_announcement_content for {district_name_llm} (Report ID: {report_id}): {error_info}")
                all_district_inserts_successful = False
            else:
                print(f"  SUCCESS: Inserted/Updated text for district '{district_name_llm}' for report ID: {report_id}")
        
        return all_district_inserts_successful

    except Exception as e:
        print(f"  ERROR: Unexpected error storing data for {local_pdf_filename} in Supabase: {e}")
        import traceback
        traceback.print_exc()
        return False

def record_pdf_processing_status(pdf_filename: str, success: bool, error_message: str = None):
    print(f"  DB_PLACEHOLDER: Would record processing status for {pdf_filename}. Success: {success}. (Skipped for now)")
    # ... existing placeholder logic ...


def main():
    """Main function to orchestrate the announcement scraping and processing."""
    start_time = datetime.now()
    print(f"Starting ADF&G announcement processing with OpenAI GPT-4o at {start_time.isoformat()}...") # Updated

    if not supabase_client:
        print("CRITICAL: Supabase client failed to initialize. (Continuing for LLM output generation)")
        
    if not openai_client:
        print("CRITICAL: OpenAI client failed to initialize. Aborting.") # Changed
        return

    # Load LLM System Prompt once
    # print(f"--- Step 0: Loading LLM System Prompt ---")
    llm_system_prompt = load_llm_prompt()
    if not llm_system_prompt:
        print(f"CRITICAL: Failed to load LLM system prompt. Aborting.")
        return
    print("INFO: LLM System prompt loaded.")

    # Scrape PDF links from the web
    print(f"\n--- Step 1: Scraping PDF links from {ADFG_URL} ---")
    scraped_pdf_infos = get_pdf_links_from_url(ADFG_URL) # List of (link_text, pdf_url)

    if not scraped_pdf_infos:
        print("INFO: No new PDF announcements found on the website or failed to scrape. Exiting.")
        return

    total_files_to_process = len(scraped_pdf_infos)
    print(f"INFO: Found {total_files_to_process} potential PDF files to process from the web.")
    
    processed_successfully = 0
    failed_files = []

    for i, (link_text, pdf_url_on_web) in enumerate(scraped_pdf_infos):
        print(f"\n--- Processing Web PDF {i+1}/{total_files_to_process}: '{link_text}' ({pdf_url_on_web}) ---")

        # Check if this PDF URL has already been processed
        try:
            print(f"  DEBUG: Initial check in 'fishing_reports' for pdf_url: {pdf_url_on_web}")
            existing_check_response = supabase_client.table("fishing_reports") \
                .select("id") \
                .eq("pdf_url", pdf_url_on_web) \
                .execute() # Changed from maybe_single()
            
            if existing_check_response is None:
                print(f"  WARN: Initial check for PDF {pdf_url_on_web} in 'fishing_reports' returned a None response object. Attempting to process.")
            elif hasattr(existing_check_response, 'error') and existing_check_response.error:
                print(f"  WARN: Could not verify if PDF {pdf_url_on_web} exists in 'fishing_reports' due to query error: {existing_check_response.error}. Attempting to process.")
            elif existing_check_response.data and len(existing_check_response.data) > 0:
                print(f"  INFO: PDF URL {pdf_url_on_web} already processed (found in 'fishing_reports' with Report ID: {existing_check_response.data[0]['id']}). Skipping.")
                continue 
            else:
                print(f"  INFO: PDF URL {pdf_url_on_web} not found in 'fishing_reports'. Will proceed with download and processing.")

        except Exception as e_check:
            print(f"  WARN: Exception during initial check for PDF {pdf_url_on_web} in 'fishing_reports': {e_check}. Attempting to process.")

        # 1. Download the PDF
        print(f"  Downloading PDF from {pdf_url_on_web}...")
        local_pdf_path = download_pdf(pdf_url_on_web, DOWNLOADED_PDFS_DIR)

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
            continue

        # 3. Process PDF text with LLM
        llm_structured_data = process_pdf_with_llm(pdf_text_content, local_pdf_filename, llm_system_prompt)

        if llm_structured_data:
            # 4. Store LLM output to a local file (optional, but good for debugging)
            store_llm_output_to_file(llm_structured_data, local_pdf_filename)
            
            # 5. Store data in Supabase, now passing the web URL for de-duplication
            if store_data_in_supabase(llm_structured_data, local_pdf_filename, pdf_text_content, pdf_url_on_web):
                processed_successfully += 1
                print(f"  SUCCESS: Data for {pdf_url_on_web} stored in Supabase.")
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
    
    end_time = datetime.now()
    print(f"\n--- Processing Summary ---")
    print(f"Finished processing at {end_time.isoformat()}.")
    print(f"Total time taken: {end_time - start_time}")
    print(f"Total PDF files found: {total_files_to_process}")
    print(f"Successfully processed and saved LLM output for: {processed_successfully} files.")
    if failed_files:
        print(f"Failed to process/save for {len(failed_files)} files:")
        for f_name in failed_files:
            print(f"  - {f_name}")
    else:
        print("All PDF files processed and outputs saved successfully (where LLM provided data).")

if __name__ == "__main__":
    main() 