#!/usr/bin/env python3

"""
Script to check an email inbox for Port Moller Test Fishery "Catch Update" emails,
parse them using an LLM, and upload the daily catch index data to Supabase.
"""

import os
import json
import imaplib
import email
from email.header import decode_header
from datetime import datetime
from typing import Optional, Union, List, Dict, Any
from zoneinfo import ZoneInfo

from supabase import create_client, Client
from dotenv import load_dotenv
import openai

# --- Environment and Credential Loading ---
print("--- Loading Environment ---")
load_dotenv()

# Supabase & OpenAI Credentials
SUPABASE_URL = os.getenv("SUPABASE_URL")
SUPABASE_KEY = os.getenv("SUPABASE_KEY")
OPENAI_API_KEY = os.getenv("OPENAI_API_KEY")

# Email Credentials
EMAIL_SERVER = os.getenv("EMAIL_SERVER")
EMAIL_ADDRESS = os.getenv("EMAIL_ADDRESS")
EMAIL_APP_PASSWORD = os.getenv("EMAIL_APP_PASSWORD")

# Validate credentials
print("\n--- Verifying Credentials ---")
creds = {
    "Supabase URL": SUPABASE_URL, "Supabase Key": SUPABASE_KEY, "OpenAI Key": OPENAI_API_KEY,
    "Email Server": EMAIL_SERVER, "Email Address": EMAIL_ADDRESS, "Email App Password": EMAIL_APP_PASSWORD
}
if not all(creds.values()):
    for name, val in creds.items():
        if not val:
            print(f"❌ Variable '{name}' NOT FOUND in environment.")
    print("CRITICAL: One or more required environment variables are missing. Aborting.")
    exit()
print("✅ All required credentials found in environment.")


# --- Client Initialization ---
try:
    openai_client = openai.OpenAI(api_key=OPENAI_API_KEY)
    print("DEBUG: OpenAI client initialized.")
except Exception as e:
    openai_client = None
    print(f"ERROR: Failed to initialize OpenAI client: {e}")

try:
    supabase_client: Client = create_client(SUPABASE_URL, SUPABASE_KEY)
    print("DEBUG: Supabase client initialized.")
except Exception as e:
    supabase_client = None
    print(f"ERROR: Failed to initialize Supabase client: {e}")


def get_email_body(msg: Any) -> str:
    """Extracts the plain text body from an email message object."""
    body = ""
    if msg.is_multipart():
        for part in msg.walk():
            content_type = part.get_content_type()
            if content_type == "text/plain":
                try:
                    body = part.get_payload(decode=True).decode()
                    break
                except Exception:
                    continue
    else:
        try:
            body = msg.get_payload(decode=True).decode()
        except Exception:
            body = ""
    return body

def fetch_and_parse_emails(llm_prompt: str) -> List[Dict[str, Any]]:
    """Connects to the email server, fetches unread PMTF emails, and parses them."""
    parsed_data_list = []
    try:
        mail = imaplib.IMAP4_SSL(EMAIL_SERVER)
        mail.login(EMAIL_ADDRESS, EMAIL_APP_PASSWORD)
        mail.select("inbox")

        # --- MODIFIED: Search using a specific timezone (Alaska) ---
        # Get the current date in the Alaska timezone to avoid server timezone issues.
        alaska_tz = ZoneInfo("America/Anchorage")
        alaska_now = datetime.now(alaska_tz)
        today = alaska_now.strftime("%d-%b-%Y")
        search_criteria = f'(SINCE "{today}" SUBJECT "PMTF Catch Update")'

        print(f"INFO: Searching for emails with criteria: {search_criteria}")
        status, messages = mail.search(None, search_criteria)
        if status != "OK":
            print("ERROR: Failed to search for emails.")
            return []

        email_ids = messages[0].split()
        if not email_ids:
            print("INFO: No new PMTF update emails found for today.")
        else:
            print(f"INFO: Found {len(email_ids)} PMTF update emails from today.")

        for email_id in email_ids:
            print(f"\n--- Processing Email ID: {email_id.decode()} ---")
            status, msg_data = mail.fetch(email_id, "(RFC822)")
            if status != "OK":
                print(f"  ERROR: Failed to fetch email {email_id.decode()}.")
                continue

            raw_email = msg_data[0][1]
            msg = email.message_from_bytes(raw_email)

            subject, encoding = decode_header(msg["Subject"])[0]
            if isinstance(subject, bytes):
                subject = subject.decode(encoding or "utf-8")
            
            body = get_email_body(msg)

            if not body:
                print("  WARN: Could not extract a plain text body from the email. Skipping.")
                continue

            # Combine subject and body for the LLM prompt for better context
            combined_content = f"Email Subject: {subject}\n\nEmail Body:\n{body}"

            print("  DEBUG: Sending content to LLM for parsing...")
            llm_data = process_email_with_llm(combined_content, llm_prompt)

            if llm_data:
                print(f"  SUCCESS: Parsed data from email.")
                parsed_data_list.append(llm_data)
                # No longer need to mark email as read, as we are searching by date.
            else:
                print("  ERROR: Failed to get structured data from LLM for this email.")

        mail.logout()

    except imaplib.IMAP4.error as e:
        print(f"CRITICAL: IMAP Error: {e}. Check credentials and server settings.")
    except Exception as e:
        print(f"CRITICAL: An unexpected error occurred during email processing: {e}")
    
    return parsed_data_list

def load_llm_prompt(prompt_file: str = "./port_moller_index/extract_port_moller_index_from_email.md") -> str:
    """Loads the LLM system prompt from a file."""
    try:
        with open(prompt_file, 'r') as f:
            return f.read()
    except Exception as e:
        print(f"ERROR: Could not read LLM prompt file {prompt_file}: {e}")
        return ""

def process_email_with_llm(email_content: str, system_prompt: str) -> Optional[Dict]:
    """Sends email text to OpenAI LLM for parsing and structuring."""
    if not openai_client: return None
    try:
        completion = openai_client.chat.completions.create(
            model="gpt-4o", response_format={"type": "json_object"},
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": email_content}
            ],
            max_tokens=2048
        )
        response_text = completion.choices[0].message.content.strip()
        return json.loads(response_text) if response_text else None
    except Exception as e:
        print(f"  ERROR: OpenAI API call failed: {e}")
        return None

def store_index_data_in_supabase(llm_data: dict) -> bool:
    """
    Stores Port Moller catch index data (summary and per-station) in Supabase.
    This function is copied from the web scraper for consistency.
    """
    if not supabase_client: return False
    
    report_date_str = llm_data.get("report_date")
    overall_index = llm_data.get("overall_daily_catch_index")
    stations_data = llm_data.get("stations", [])

    if not report_date_str or overall_index is None:
        print("  ERROR: 'report_date' or 'overall_daily_catch_index' missing from LLM data.")
        return False

    try:
        # Check if data for this date already exists
        res = supabase_client.table("port_moller_daily_summaries").select("report_date").eq("report_date", report_date_str).execute()
        if res.data:
            print(f"  INFO: Data for report date {report_date_str} already exists in the database. Skipping insertion.")
            return True # Consider it a success if data is already there

        # 1. Insert summary record
        summary_record = {"report_date": report_date_str, "overall_daily_catch_index": overall_index}
        summary_insert_res = supabase_client.table("port_moller_daily_summaries").insert(summary_record).execute()
        if hasattr(summary_insert_res, 'error') and summary_insert_res.error:
            print(f"  ERROR: Failed to insert summary data for {report_date_str}: {summary_insert_res.error}")
            return False
        print(f"  SUCCESS: Inserted summary record for {report_date_str}.")

        # 2. Insert per-station records
        if stations_data:
            records_to_insert = [
                {"report_date": report_date_str, "station_code": s["station_code"], "daily_catch_index": s["daily_catch_index"]}
                for s in stations_data
            ]
            station_insert_res = supabase_client.table("port_moller_catch_indices").insert(records_to_insert).execute()
            if hasattr(station_insert_res, 'error') and station_insert_res.error:
                print(f"  CRITICAL: Failed to insert station data for {report_date_str} after summary was inserted: {station_insert_res.error}")
                # Consider adding logic here to delete the summary record to allow a re-run.
                return False
            print(f"  SUCCESS: Inserted {len(station_insert_res.data)} station records.")
        return True
    except Exception as e:
        print(f"  ERROR: Unexpected error during Supabase storage for {report_date_str}: {e}")
        return False


def main():
    """Main function to orchestrate the email scraping and data processing."""
    start_time = datetime.now()
    print(f"Starting Port Moller Catch Index EMAIL Scraper at {start_time.isoformat()}...")

    if not all([openai_client, supabase_client]):
        print("CRITICAL: A client failed to initialize. Aborting.")
        return

    llm_system_prompt = load_llm_prompt()
    if not llm_system_prompt:
        print("CRITICAL: Failed to load LLM system prompt. Aborting.")
        return
    print("INFO: LLM System prompt loaded.")

    # Fetch and parse all unread PMTF emails
    all_parsed_data = fetch_and_parse_emails(llm_system_prompt)

    if not all_parsed_data:
        print("INFO: No new data was parsed from emails.")
    else:
        print(f"\n--- Storing {len(all_parsed_data)} new reports in Supabase ---")
        successful_inserts = 0
        for data in all_parsed_data:
            if store_index_data_in_supabase(data):
                successful_inserts += 1
        print(f"INFO: Successfully stored {successful_inserts}/{len(all_parsed_data)} reports.")


    print(f"\n--- Processing Summary ---")
    print(f"Finished at: {(datetime.now()).isoformat()}")
    print(f"Time taken: {datetime.now() - start_time}")

if __name__ == "__main__":
    main() 