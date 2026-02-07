#!/usr/bin/env python3
"""
Process a single ADF&G announcement PDF:
1. Extract text.
2. Get structured JSON from LLM.
3. Print JSON.
4. Insert structured data into Supabase.
"""

import os
import json
from datetime import datetime, timezone
import sys

import fitz  # PyMuPDF
from supabase import create_client, Client
from dotenv import load_dotenv
import openai

# --- Environment Variable Loading and Client Initialization ---
load_dotenv()

SUPABASE_URL = os.getenv("SUPABASE_URL")
SUPABASE_KEY = os.getenv("SUPABASE_KEY")
OPENAI_API_KEY = os.getenv("OPENAI_API_KEY")

if not SUPABASE_URL or not SUPABASE_KEY:
    raise ValueError("Missing Supabase credentials. Set SUPABASE_URL and SUPABASE_KEY in .env")
if not OPENAI_API_KEY:
    raise ValueError("Missing OPENAI_API_KEY in .env file.")

try:
    supabase_client: Client = create_client(SUPABASE_URL, SUPABASE_KEY)
    print("DEBUG: Supabase client initialized.")
except Exception as e:
    print(f"ERROR: Failed to initialize Supabase client: {e}")
    supabase_client = None

try:
    openai_client = openai.OpenAI(api_key=OPENAI_API_KEY)
    print("DEBUG: OpenAI client initialized.")
except Exception as e:
    print(f"ERROR: Failed to initialize OpenAI client: {e}")
    openai_client = None

# --- Helper Functions (copied from announcement_scraper.py) ---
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

def load_llm_prompt(prompt_file: str = "extract_announcement.md") -> str:
    """Loads the LLM system prompt from a file.""""
    try:
        with open(prompt_file, 'r', encoding='utf-8') as f:
            prompt = f.read()
        return prompt
    except FileNotFoundError:
        print(f"ERROR: LLM prompt file {prompt_file} not found.")
        return ""
    except Exception as e:
        print(f"ERROR: Could not read LLM prompt file {prompt_file}: {e}")
        return ""

def process_pdf_with_llm(pdf_text: str, pdf_filename: str, system_prompt: str) -> dict | None:
    if not openai_client: print("  ERROR: OpenAI client not initialized."); return None
    if not system_prompt: print("  ERROR: LLM system prompt empty."); return None
    print(f"  DEBUG: Sending text from {pdf_filename} (len: {len(pdf_text)}) to OpenAI gpt-4o...")
    try:
        completion = openai_client.chat.completions.create(
            model="gpt-4o", response_format={"type": "json_object"},
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": f"PDF: '{pdf_filename}'\n\n{pdf_text}"}
            ],
            max_tokens=4000
        )
        response_text = completion.choices[0].message.content.strip()
        if not response_text: print(f"  ERROR: LLM response empty for {pdf_filename}."); return None
        try:
            parsed_json = json.loads(response_text)
            if isinstance(parsed_json, dict) and "processed_districts" in parsed_json:
                return parsed_json
            else:
                print(f"  ERROR: LLM JSON '{pdf_filename}' wrong structure/missing key.")
                print(f"    LLM Response: {response_text[:500]}...")
                return None
        except json.JSONDecodeError as e:
            print(f"  ERROR: JSONDecodeError for {pdf_filename} (JSON mode): {e}")
            print(f"    LLM Response: {response_text[:500]}...")
            return None
    except Exception as e:
        print(f"  ERROR: OpenAI API call failed for {pdf_filename}: {e}")
        return None

def get_district_id(name_llm: str, client: Client) -> str | None:
    if not client: return None
    try:
        res, _ = client.table("districts").select("id").ilike("name", name_llm).limit(1).execute()
        return res[1][0]['id'] if res and res[1] else None
    except Exception as e: print(f"    ERROR querying district ID for '{name_llm}': {e}"); return None

def get_sub_district_id(p_dist_id: str, name_llm: str, client: Client, p_dist_name: str) -> str | None:
    if not client or not p_dist_id: return None
    target_name = name_llm.strip()
    gen_name = f"{p_dist_name} - General"
    if target_name == "" or target_name.lower() in ["main district", p_dist_name.lower(), "all sections"]:
        target_name = gen_name
    if p_dist_name == "Togiak" and "Cape Pierce" in target_name and "Osviak" in target_name and "Matogak" in target_name:
        print(f"    INFO: Combined Togiak name '{target_name}' requires multi-ID lookup (not implemented in this getter).")
        # For simplicity, this getter will fail to find a direct match for combined names.
        # The main loop will handle splitting and multiple inserts for this case.
    try:
        res, _ = client.table("sub_districts").select("id").eq("district_id", p_dist_id).ilike("name", target_name).limit(1).execute()
        return res[1][0]['id'] if res and res[1] else None
    except Exception as e: print(f"    ERROR querying sub-district ID for '{target_name}': {e}"); return None

def parse_dt(dt_str: str | None) -> str | None:
    if not dt_str: return None
    try:
        dt = datetime.fromisoformat(dt_str.replace('Z', '+00:00'))
        return dt.astimezone(timezone.utc).isoformat()
    except ValueError: print(f"    WARN: Bad datetime str '{dt_str}'."); return None

GEAR_MAP = {"drift gillnet": "drift gillnet", "set gillnet": "set gillnet", "all": "both"}

def store_structured_data(llm_output: dict, pdf_fn: str, pdf_txt: str, client: Client):
    if not client: print("ERROR: Supabase client N/A."); return
    if not llm_output or "processed_districts" not in llm_output: print("ERROR: Invalid LLM JSON."); return
    districts_llm = llm_output.get("processed_districts", [])
    if not districts_llm: print("WARN: No districts in LLM output."); return

    first_dist_llm = districts_llm[0]
    rpt_data = {"report_type": "announcement", "raw_pdf_path": pdf_fn, "pdf_text": pdf_txt}
    ann_id_parts = first_dist_llm.get("announcementId", "").split("_")
    if ann_id_parts: rpt_data["announcement_number"] = ann_id_parts[-1]
    dt_issued_str = first_dist_llm.get("dateIssued")
    if dt_issued_str:
        try:
            dt_is = datetime.fromisoformat(dt_issued_str.replace("Z", "+00:00"))
            rpt_data["date_issued"] = dt_is.strftime("%Y-%m-%d")
            rpt_data["time_issued"] = dt_is.astimezone(timezone.utc).strftime("%H:%M:%S")
        except ValueError: print(f"  WARN: Bad dateIssued '{dt_issued_str}' for report.")
    rpt_data["announcement_type"] = first_dist_llm.get("announcementType", f"Fishery Announcement for {first_dist_llm.get('district', 'N/A')}")
    rpt_data["source_office"] = first_dist_llm.get("sourceOffice")
    rpt_data["contact_phone"] = first_dist_llm.get("contactPhone")
    rpt_data["emergency_orders"] = first_dist_llm.get("emergencyOrders", [])
    
    print(f"  INFO: Inserting into 'fishing_reports': { {k: v for k, v in rpt_data.items() if k != 'pdf_text'} }")
    try:
        res, _ = client.table("fishing_reports").insert(rpt_data).execute()
        rpt_id = res[1][0]['id'] if res and res[1] else None
        if not rpt_id: print(f"    ERROR: Failed fishing_reports insert. Resp: {res}"); return
        print(f"    SUCCESS: fishing_reports ID: {rpt_id}")
    except Exception as e: print(f"    ERROR: fishing_reports insert ex: {e}"); return

    for dist_llm in districts_llm:
        main_dist_name = dist_llm.get("district")
        if not main_dist_name: print("  WARN: LLM district missing name."); continue
        print(f"    Processing LLM district: {main_dist_name}")
        db_dist_id = get_district_id(main_dist_name, client)
        if not db_dist_id: print(f"      SKIPPING: '{main_dist_name}' not in master list."); continue

        add_data = {
            "report_id": rpt_id, "district_id": db_dist_id,
            "llm_announcement_id": dist_llm.get("announcementId"),
            "llm_notes_raw": dist_llm.get("notes", []),
            "llm_emergency_orders_raw": dist_llm.get("emergencyOrders", []),
            "llm_restrictions_raw": dist_llm.get("restrictions"),
            "llm_current_status_raw": dist_llm.get("currentStatus")
        }
        print(f"      INFO: Inserting 'announcement_district_details' for DB dist_id {db_dist_id}")
        try:
            res, _ = client.table("announcement_district_details").insert(add_data).execute()
            ann_detail_id = res[1][0]['id'] if res and res[1] else None
            if not ann_detail_id: print(f"        ERROR: Failed ann_dist_details insert. Resp: {res}"); continue
            print(f"        SUCCESS: ann_dist_details ID: {ann_detail_id}")
        except Exception as e: print(f"        ERROR: ann_dist_details insert ex: {e}"); continue

        current_status = add_data.get("llm_current_status_raw", {}); subs_llm = current_status.get("subdistricts", []) if isinstance(current_status, dict) else []
        
        if not subs_llm and isinstance(current_status, dict) and current_status.get("weeklySchedule"):
            print(f"      INFO: General weeklySchedule for {main_dist_name}.")
            gen_sub_id = get_sub_district_id(db_dist_id, "Main District", client, main_dist_name)
            if gen_sub_id:
                op_data = {
                    "announcement_district_detail_id": ann_detail_id, "sub_district_id": gen_sub_id,
                    "gear_type": GEAR_MAP.get(str(current_status.get("gear","all")).lower(), "both"),
                    "weekly_schedule_text": json.dumps(current_status.get("weeklySchedule")) if isinstance(current_status.get("weeklySchedule"), dict) else str(current_status.get("weeklySchedule")),
                    "raw_opening_text_from_llm": json.dumps({"weeklySchedule": current_status.get("weeklySchedule")})
                }
                print(f"            INFO: Inserting general weekly opening: { {k:v for k,v in op_data.items() if k != 'raw_opening_text_from_llm'} }")
                try: client.table("fishery_openings").insert(op_data).execute()
                except Exception as e: print(f"              ERROR: General weekly opening insert ex: {e}")
            else: print(f"      WARN: Cannot map general sub-district for weekly schedule of {main_dist_name}")
            continue

        for sub_llm_obj in subs_llm:
            sub_name_llm = sub_llm_obj.get("name")
            if sub_name_llm is None: print("        WARN: LLM sub-district no name."); continue
            print(f"          Processing LLM sub: '{sub_name_llm}'")
            
            names_to_process = [sub_name_llm]
            if main_dist_name == "Togiak" and "Cape Pierce" in sub_name_llm and "Osviak" in sub_name_llm and "Matogak" in sub_name_llm:
                names_to_process = ["Cape Pierce Section", "Osviak Section", "Matogak Section"]
                print(f"            INFO: Split Togiak name to: {names_to_process}")

            for s_name_iter in names_to_process:
                db_sub_id = get_sub_district_id(db_dist_id, s_name_iter, client, main_dist_name)
                if not db_sub_id: print(f"            SKIPPING: '{s_name_iter}' not mapped."); continue
                openings = sub_llm_obj.get("openings", []); openings_list = [openings] if isinstance(openings, dict) else openings
                if not isinstance(openings_list, list): openings_list = []

                for opening_obj in openings_list:
                    if not isinstance(opening_obj, dict): print(f"            WARN: Opening not dict: {opening_obj}"); continue
                    op_data = {
                        "announcement_district_detail_id": ann_detail_id, "sub_district_id": db_sub_id,
                        "gear_type": GEAR_MAP.get(str(sub_llm_obj.get("gear")).lower()),
                        "start_datetime_utc": parse_dt(opening_obj.get("openTime")),
                        "end_datetime_utc": parse_dt(opening_obj.get("closeTime")),
                        "weekly_schedule_text": sub_llm_obj.get("weeklySchedule") if isinstance(sub_llm_obj.get("weeklySchedule"), str) else None,
                        "raw_opening_text_from_llm": json.dumps(opening_obj)
                    }
                    if op_data["gear_type"] is None: print(f"            WARN: Unknown gear '{sub_llm_obj.get('gear')}'. Nulling.")
                    print(f"            INFO: Inserting fishery_opening: { {k:v for k,v in op_data.items() if k != 'raw_opening_text_from_llm'} }")
                    try: client.table("fishery_openings").insert(op_data).execute()
                    except Exception as e: print(f"              ERROR: fishery_openings insert ex: {e}")
    print("\n--- DB Insertion Complete ---")

def main():
    if not supabase_client or not openai_client: print("CRITICAL: Client init failed."); sys.exit(1)
    if len(sys.argv) < 2: print("Usage: python process_single_pdf.py <path_to_pdf_file>"); sys.exit(1)
    pdf_path_arg = sys.argv[1]
    if not os.path.exists(pdf_path_arg): print(f"ERROR: PDF not found: {pdf_path_arg}"); sys.exit(1)
    
    pdf_fn = os.path.basename(pdf_path_arg)
    print(f"Processing: {pdf_fn} at {datetime.now().isoformat()}...")

    prompt = load_llm_prompt()
    if not prompt: print("CRITICAL: LLM prompt load failed."); sys.exit(1)
    print("INFO: LLM Prompt loaded.")

    text = extract_text_from_pdf(pdf_path_arg)
    if not text: print(f"ERROR: Text extraction for {pdf_fn} failed."); sys.exit(1)
    print(f"INFO: Text extracted (length: {len(text)}).")

    llm_output = process_pdf_with_llm(text, pdf_fn, prompt)
    if llm_output:
        print("\n--- LLM JSON Output ---"); print(json.dumps(llm_output, indent=2)); print("--- End LLM JSON ---\n")
        print("--- Storing Data in Supabase ---")
        store_structured_data(llm_output, pdf_fn, text, supabase_client)
    else: print(f"ERROR: No structured data from LLM for {pdf_fn}.")
    print(f"\nFinished {pdf_fn} at {datetime.now().isoformat()}.")

if __name__ == "__main__":
    main() 