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

def store_data_in_supabase(llm_data: dict, pdf_filename: str, pdf_text_content: str):
    """Stores the structured data from the LLM into Supabase tables using the new schema, handling duplicates based on content."""
    if not supabase_client:
        print("  ERROR: Supabase client not initialized. Cannot store data.")
        return False

    print(f"  INFO: Attempting to store data for {pdf_filename} in Supabase (content-based de-duplication)...")

    try:
        report_details = llm_data.get("report_details")
        if not report_details:
            print(f"  ERROR: 'report_details' not found in LLM output for {pdf_filename}. Cannot proceed.")
            return False

        date_issued_str = report_details.get("date_issued")
        time_issued_str = report_details.get("time_issued")
        llm_announcement_number = report_details.get("announcement_number_raw")
        llm_source_office = report_details.get("source_office")

        parsed_report_date = None
        parsed_report_time = None

        if not date_issued_str or not time_issued_str: # Critical for de-duplication
            print(f"  ERROR: date_issued or time_issued missing in report_details for {pdf_filename}. Cannot reliably de-duplicate or insert.")
            return False
        
        try:
            parsed_report_date = datetime.fromisoformat(date_issued_str).date()
            if '+' in time_issued_str or time_issued_str.count('-') > 1 or time_issued_str.endswith('Z'):
                full_datetime_str = f"{date_issued_str}T{time_issued_str.replace('Z', '+00:00')}"
                dt_obj_with_tz = datetime.fromisoformat(full_datetime_str)
                parsed_report_time = dt_obj_with_tz.time() 
            else:
                parsed_report_time = datetime.strptime(time_issued_str, "%H:%M:%S").time()
        except ValueError as e:
            print(f"  ERROR: Could not parse date_issued '{date_issued_str}' or time_issued '{time_issued_str}': {e}. Cannot reliably de-duplicate or insert.")
            return False

        # === TEST QUERY TO CHECK SUPABASE CLIENT STATE ===
        try:
            print("  DEBUG: Attempting a test query to 'districts' table...")
            test_query_response = supabase_client.table("districts").select("id, name").limit(1).execute()
            if test_query_response is None:
                print("  CRITICAL DEBUG: Test query to 'districts' ALSO returned None!")
            elif hasattr(test_query_response, 'error') and test_query_response.error:
                print(f"  CRITICAL DEBUG: Test query to 'districts' failed: {test_query_response.error}")
            elif hasattr(test_query_response, 'data'):
                print(f"  DEBUG: Test query to 'districts' successful. Data (or empty if no districts): {test_query_response.data}")
            else:
                print("  CRITICAL DEBUG: Test query to 'districts' returned an unexpected object type.")
        except Exception as test_e:
            print(f"  CRITICAL DEBUG: Exception during test query to 'districts': {test_e}")
        # === END TEST QUERY ===

        # De-duplication Check (Restored full logic)
        report_id = None
        # print(f"  DEBUG: Checking for existing report with date_issued: {str(parsed_report_date)} (without maybe_single)")
        query = supabase_client.table("fishing_reports") \
            .select("id") \
            .eq("date_issued", str(parsed_report_date)) \
            .eq("time_issued", str(parsed_report_time))
        
        if llm_announcement_number is not None:
            query = query.eq("announcement_number", llm_announcement_number)
        else:
            query = query.is_("announcement_number", None)
            
        if llm_source_office is not None:
            query = query.eq("source_office", llm_source_office)
        else:
            query = query.is_("source_office", None)
            
        existing_report_query_response = query.execute() # Removed .maybe_single()

        current_pdf_path = f"adfg_pdfs/{pdf_filename}" # Still useful for the raw_pdf_path column

        # Defensive check: Ensure a response object was returned
        if existing_report_query_response is None:
            print("  CRITICAL ERROR: Supabase query execution returned None. This indicates a severe issue with the client or query.")
            return False

        # Check for an error attribute in the response
        if hasattr(existing_report_query_response, 'error') and existing_report_query_response.error:
            print(f"  ERROR: Supabase query for existing report failed: {existing_report_query_response.error}")
            # If the query itself failed, we cannot reliably de-duplicate or proceed.
            return False

        # Now it should be safe to access .data
        # existing_report_query_response.data will be a list of matching rows, or an empty list if no match.
        if existing_report_query_response.data: # Check if the list is not empty
            # A matching report was found. Since we expect at most one with the full de-duplication criteria,
            # we would take the first one if we weren't using a simplified query for debugging.
            # For now, with simplified query, this might pick up an unintended existing report if multiple share a date.
            # However, the goal here is to establish that the query and response object are valid.
            # If multiple are returned by this simplified query, we'll just use the first one for now.
            report_id = existing_report_query_response.data[0]['id']
            print(f"  INFO: Matching report found with ID: {report_id} (Based on current query criteria).")
            print(f"         Deleting existing district content for this report and re-inserting to ensure it's up-to-date...")
            
            delete_content_response = supabase_client.table("district_announcement_content").delete().eq("report_id", report_id).execute()
            if hasattr(delete_content_response, 'error') and delete_content_response.error:
                print(f"  WARN: Issue deleting old district content for report ID {report_id}: {delete_content_response.error}")

            update_report_data = {
                "raw_pdf_path": current_pdf_path,
                "pdf_text": pdf_text_content,
                 # Update other fields from report_details if they might have changed
                "announcement_number": llm_announcement_number,
                "source_office": llm_source_office,
                "date_issued": str(parsed_report_date), # Ensure these are also updated
                "time_issued": str(parsed_report_time)
            }
            update_response = supabase_client.table("fishing_reports").update(update_report_data).eq("id", report_id).execute()
            if hasattr(update_response, 'error') and update_response.error:
                 print(f"  WARN: Failed to update metadata for existing report ID {report_id}: {update_response.error}")

        else: # No existing report found (data is an empty list or None)
            print(f"  INFO: No existing report found for criteria. Inserting new report for {pdf_filename}.")
            report_insert_data = {
                "report_type": "announcement",
                "announcement_number": llm_announcement_number,
                "date_issued": str(parsed_report_date),
                "time_issued": str(parsed_report_time),
                "source_office": llm_source_office,
                "raw_pdf_path": current_pdf_path,
                "pdf_text": pdf_text_content
            }
            report_response = supabase_client.table("fishing_reports").insert(report_insert_data).execute()
            if not report_response.data or not report_response.data[0].get('id'):
                error_info = report_response.error if hasattr(report_response, 'error') and report_response.error else "No data returned or ID missing"
                print(f"  ERROR: Failed to insert new record into fishing_reports for {pdf_filename}: {error_info}")
                return False
            report_id = report_response.data[0]['id']
            print(f"  SUCCESS: Inserted new record into fishing_reports with ID: {report_id}")

        # Proceed to insert/re-insert district_announcement_content
        district_texts = llm_data.get("district_texts")
        if not district_texts:
            print(f"  WARN: 'district_texts' not found or empty in LLM output for {pdf_filename}.")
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
        print(f"  ERROR: Unexpected error storing data for {pdf_filename} in Supabase: {e}")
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

    adfg_pdfs_folder = "adfg_pdfs"
    # pdf_files = glob.glob(os.path.join(adfg_pdfs_folder, "*.pdf")) # Commented out
    hardcoded_pdf_filename = "1684255470.pdf"  # Hardcoded PDF
    pdf_files = [os.path.join(adfg_pdfs_folder, hardcoded_pdf_filename)]


    if not pdf_files or not os.path.exists(pdf_files[0]): # Check if the hardcoded file exists
        print(f"ERROR: Hardcoded PDF file {hardcoded_pdf_filename} not found in {adfg_pdfs_folder}. Aborting.")
        return

    print(f"INFO: Found 1 PDF file to process: {hardcoded_pdf_filename}.")
    
    total_files = len(pdf_files)
    processed_successfully = 0
    failed_files = []

    for i, pdf_path in enumerate(pdf_files):
        pdf_filename = os.path.basename(pdf_path)
        print(f"\n--- Processing PDF {i+1}/{total_files}: {pdf_filename} ---")

        # 1. Extract text from the PDF
        pdf_text_content = extract_text_from_pdf(pdf_path)
        if not pdf_text_content:
            print(f"  ERROR: Failed to get text content from {pdf_filename}. Skipping.")
            failed_files.append(pdf_filename + " (text extraction failed)")
            # record_pdf_processing_status(pdf_filename, success=False, error_message="Text extraction failed") # Not to DB for now
            continue

        # 2. Process PDF text with LLM
        llm_structured_data = process_pdf_with_llm(pdf_text_content, pdf_filename, llm_system_prompt)

        if llm_structured_data:
            # 3. Store LLM output to a file
            if store_llm_output_to_file(llm_structured_data, pdf_filename):
                processed_successfully +=1
            else:
                failed_files.append(pdf_filename + " (saving LLM output failed)")
            
            # ACTUAL DB storage
            if not store_data_in_supabase(llm_structured_data, pdf_filename, pdf_text_content):
                failed_files.append(pdf_filename + " (Supabase storage failed)")
            # record_pdf_processing_status(pdf_filename, success=True) # Not to DB for now
        else:
            print(f"  ERROR: Failed to get structured data from LLM for {pdf_filename}. Skipping file save.")
            failed_files.append(pdf_filename + " (LLM processing failed or returned no data)")
            # record_pdf_processing_status(pdf_filename, success=False, error_message="LLM processing failed") # Not to DB for now
    
    end_time = datetime.now()
    print(f"\n--- Processing Summary ---")
    print(f"Finished processing at {end_time.isoformat()}.")
    print(f"Total time taken: {end_time - start_time}")
    print(f"Total PDF files found: {total_files}")
    print(f"Successfully processed and saved LLM output for: {processed_successfully} files.")
    if failed_files:
        print(f"Failed to process/save for {len(failed_files)} files:")
        for f_name in failed_files:
            print(f"  - {f_name}")
    else:
        print("All PDF files processed and outputs saved successfully (where LLM provided data).")

if __name__ == "__main__":
    main() 