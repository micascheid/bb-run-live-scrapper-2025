#!/usr/bin/env python3

"""
Script to process Port Moller Test Fishery "Catch Update" PDFs, parse them,
and upload the daily catch index data to Supabase.
Uses OpenAI's GPT-4o model.
"""

import os
import json
from datetime import datetime
import fitz  # PyMuPDF
from supabase import create_client, Client
from dotenv import load_dotenv, find_dotenv
import openai

# --- Verbose Environment Loading ---
print("--- Loading Environment ---")
env_path = find_dotenv()
if not env_path:
    print("\nCRITICAL ERROR: Could not find the .env file.")
    print("Please ensure a file named exactly '.env' exists in your project's root directory.")
    exit()

print(f"Found .env file at: {env_path}")
load_dotenv(dotenv_path=env_path)
print("Successfully loaded .env file.")

# Supabase credentials
SUPABASE_URL = os.getenv("SUPABASE_URL")
SUPABASE_KEY = os.getenv("SUPABASE_KEY")
# OpenAI credentials
OPENAI_API_KEY = os.getenv("OPENAI_API_KEY")

# Validate credentials
print("\n--- Verifying Credentials ---")
if not SUPABASE_URL:
    print("❌ Variable 'SUPABASE_URL' NOT FOUND in environment.")
if not SUPABASE_KEY:
    print("❌ Variable 'SUPABASE_KEY' NOT FOUND in environment.")
if not OPENAI_API_KEY:
    print("❌ Variable 'OPENAI_API_KEY' NOT FOUND in environment.")

if not all([SUPABASE_URL, SUPABASE_KEY, OPENAI_API_KEY]):
    print("CRITICAL: One or more required environment variables are missing. Aborting.")
    exit()

print("✅ All required credentials found in environment.")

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

LLM_OUTPUTS_DIR = "llm_outputs_pm_index"  # New output directory
PDF_SOURCE_DIR = "port_moller_index"      # Directory containing the PDFs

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

def load_llm_prompt(prompt_file: str = "./port_moller_index/extract_port_moller_index.md") -> str:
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
    if not openai_client or not system_prompt:
        print("  ERROR: OpenAI client or system prompt not available. Cannot process with LLM.")
        return None
    
    try:
        completion = openai_client.chat.completions.create(
            model="gpt-4o",
            response_format={"type": "json_object"},
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": f"Here is the content of the PDF file named '{pdf_filename}':\n\n{pdf_text}"}
            ],
            max_tokens=2048
        )
        response_text = completion.choices[0].message.content.strip()
        if response_text:
            return json.loads(response_text)
        else:
            print(f"  ERROR: LLM response was empty for {pdf_filename}.")
            return None
    except json.JSONDecodeError as e:
        print(f"  ERROR: JSONDecodeError for {pdf_filename}: {e}")
        print(f"    LLM Response that failed parsing: {response_text[:500]}...")
        return None
    except Exception as e:
        print(f"  ERROR: OpenAI API call failed for {pdf_filename}: {e}")
        return None

def store_llm_output_to_file(llm_data: dict, pdf_filename: str):
    """Saves the LLM's JSON output to a file for debugging."""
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

def store_index_data_in_supabase(llm_data: dict) -> bool:
    """
    Stores Port Moller catch index data in Supabase, preventing duplicates.
    It first inserts the summary data, then the per-station data.
    De-duplication is based on the 'report_date' in the 'port_moller_daily_summaries' table.
    """
    if not supabase_client:
        print("  ERROR: Supabase client not initialized. Cannot store data.")
        return False

    report_date = llm_data.get("report_date")
    overall_index = llm_data.get("overall_daily_catch_index")
    stations_data = llm_data.get("stations", [])

    if not report_date:
        print("  ERROR: 'report_date' is missing from LLM data. Cannot proceed.")
        return False
    
    # The overall index could be 0, so we check if it's None
    if overall_index is None:
        print("  ERROR: 'overall_daily_catch_index' is missing from LLM data. Cannot proceed.")
        return False

    print(f"  INFO: Attempting to store catch index data for report date: {report_date}...")

    try:
        # De-duplication Check: Check the new summary table for the report_date.
        # This is now the main gatekeeper for all data related to this date.
        existing_summary_res = supabase_client.table("port_moller_daily_summaries") \
            .select("id") \
            .eq("report_date", report_date) \
            .limit(1) \
            .execute()

        if hasattr(existing_summary_res, 'error') and existing_summary_res.error:
            print(f"  ERROR: Supabase query to check for existing summary data failed: {existing_summary_res.error}")
            return False

        if existing_summary_res.data:
            print(f"  INFO: Summary data for report date {report_date} already exists. Skipping all insertions.")
            return True

        # 1. Insert into the summary table first.
        summary_record = {
            "report_date": report_date,
            "overall_daily_catch_index": overall_index
        }
        print(f"  DEBUG: Inserting summary record for {report_date}.")
        summary_insert_res = supabase_client.table("port_moller_daily_summaries").insert(summary_record).execute()

        if hasattr(summary_insert_res, 'error') and summary_insert_res.error:
            print(f"  ERROR: Failed to insert summary data for {report_date}: {summary_insert_res.error}")
            return False
        
        print(f"  SUCCESS: Inserted summary record for {report_date}.")

        # 2. If summary insert is successful, insert the per-station data.
        if not stations_data:
            print(f"  WARN: No 'stations' data found in LLM output for report date {report_date}. Summary record was still inserted.")
            return True

        records_to_insert = []
        for station in stations_data:
            records_to_insert.append({
                "report_date": report_date,
                "station_code": station.get("station_code"),
                "daily_catch_index": station.get("daily_catch_index")
            })
        
        print(f"  DEBUG: Inserting {len(records_to_insert)} station records for {report_date}.")
        
        station_insert_res = supabase_client.table("port_moller_catch_indices").insert(records_to_insert).execute()

        if hasattr(station_insert_res, 'error') and station_insert_res.error:
            # This is not ideal, as the summary is in but the details are not.
            # However, the de-duplication check will prevent this from being re-run automatically.
            # Manual intervention would be required if this fails.
            print(f"  CRITICAL: Failed to insert station-level catch index data for {report_date} after summary was inserted: {station_insert_res.error}")
            return False
        
        print(f"  SUCCESS: Inserted {len(station_insert_res.data)} station-level catch index records for {report_date}.")
        return True

    except Exception as e:
        print(f"  ERROR: Unexpected error storing catch index data for {report_date}: {e}")
        import traceback
        traceback.print_exc()
        return False

def main():
    """Main function to orchestrate the Port Moller catch index data extraction."""
    start_time = datetime.now()
    print(f"Starting Port Moller Catch Index PDF processing at {start_time.isoformat()}...")

    if not openai_client or not supabase_client:
        print("CRITICAL: OpenAI or Supabase client failed to initialize. Aborting.")
        return

    llm_system_prompt = load_llm_prompt()
    if not llm_system_prompt:
        print("CRITICAL: Failed to load LLM system prompt. Aborting.")
        return
    print("INFO: LLM System prompt for catch indices loaded.")

    # Use the specified PDF file for processing
    pdf_filename = "PMTF Catch Update #4, June 13, 2025.pdf"
    pdf_path = os.path.join(PDF_SOURCE_DIR, pdf_filename)

    if not os.path.exists(pdf_path):
        print(f"ERROR: Sample PDF file '{pdf_filename}' not found in '{PDF_SOURCE_DIR}'. Aborting.")
        return

    print(f"--- Processing PDF: {pdf_filename} ---")

    pdf_text_content = extract_text_from_pdf(pdf_path)
    if not pdf_text_content:
        print(f"  ERROR: Failed to get text content from {pdf_filename}. Aborting.")
        return

    llm_structured_data = process_pdf_with_llm(pdf_text_content, pdf_filename, llm_system_prompt)

    if llm_structured_data:
        store_llm_output_to_file(llm_structured_data, pdf_filename)
        
        if store_index_data_in_supabase(llm_structured_data):
            print(f"  SUCCESS: Catch index data for {pdf_filename} handled successfully.")
        else:
            print(f"  ERROR: Failed to store catch index data for {pdf_filename} in Supabase.")
    else:
        print(f"  ERROR: Failed to get structured data from LLM for {pdf_filename}.")
    
    end_time = datetime.now()
    print(f"\n--- Processing Summary ---")
    print(f"Finished processing at {end_time.isoformat()}.")
    print(f"Total time taken: {end_time - start_time}")

if __name__ == "__main__":
    main() 