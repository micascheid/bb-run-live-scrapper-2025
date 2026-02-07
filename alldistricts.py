import json
import os
import glob

LLM_OUTPUTS_DIR = "llm_outputs"

def get_district_subdistrict_pairs():
    """
    Reads all JSON files from the LLM_OUTPUTS_DIR, parses them,
    and returns a set of unique (main_district, sub_district_name) pairs.
    """
    if not os.path.exists(LLM_OUTPUTS_DIR):
        print(f"ERROR: Directory '{LLM_OUTPUTS_DIR}' not found.")
        return set()

    json_files = glob.glob(os.path.join(LLM_OUTPUTS_DIR, "*.json"))
    if not json_files:
        print(f"No JSON files found in '{LLM_OUTPUTS_DIR}'.")
        return set()

    print(f"Found {len(json_files)} JSON files to process...")
    
    unique_pairs = set()
    processed_files = 0
    failed_files = []

    for filepath in json_files:
        filename = os.path.basename(filepath)
        try:
            with open(filepath, 'r', encoding='utf-8') as f:
                data = json.load(f)
            
            if "processed_districts" in data and isinstance(data["processed_districts"], list):
                for district_data in data["processed_districts"]:
                    main_district = district_data.get("district")
                    if not main_district:
                        # print(f"  WARN: Missing 'district' key in {filename}")
                        continue

                    current_status = district_data.get("currentStatus", {})
                    subdistricts = current_status.get("subdistricts", [])

                    if not subdistricts: # If subdistricts array is empty or missing
                        # Add main district with a placeholder if you want to see it even without subdistricts listed
                        # For now, we only care about explicitly named subdistricts.
                        # You could add: unique_pairs.add((main_district, None)) or (main_district, "N/A_if_empty")
                        pass
                    elif isinstance(subdistricts, list):
                        for sub_district_info in subdistricts:
                            if isinstance(sub_district_info, dict):
                                sub_district_name = sub_district_info.get("name")
                                if sub_district_name is not None: # Include empty strings if LLM provides them
                                    unique_pairs.add((main_district, sub_district_name))
                                else:
                                    # print(f"  WARN: Subdistrict in {filename} for {main_district} missing 'name' key.")
                                    pass # Or add (main_district, "NAME_MISSING")
                            else:
                                # print(f"  WARN: Subdistrict entry in {filename} for {main_district} is not a dict: {sub_district_info}")
                                pass
                    else:
                        # print(f"  WARN: 'subdistricts' in {filename} for {main_district} is not a list: {subdistricts}")
                        pass
            else:
                # print(f"  WARN: Missing 'processed_districts' key or it's not a list in {filename}")
                failed_files.append(f"{filename} (missing 'processed_districts' or not a list)")
            processed_files +=1
        except json.JSONDecodeError as e:
            print(f"  ERROR: Failed to decode JSON from {filename}: {e}")
            failed_files.append(f"{filename} (JSONDecodeError)")
        except Exception as e:
            print(f"  ERROR: An unexpected error occurred processing {filename}: {e}")
            failed_files.append(f"{filename} (Unexpected Error)")
            
    print(f"\nProcessed {processed_files} files.")
    if failed_files:
        print("\nFiles that failed to process or had issues:")
        for f_name in failed_files:
            print(f"  - {f_name}")
            
    return unique_pairs

if __name__ == "__main__":
    pairs = get_district_subdistrict_pairs()
    
    if pairs:
        print("\n--- Unique (Main District, Sub-District Name) Pairs Found ---")
        # Group by main district for better readability
        grouped_by_main = {}
        for main, sub in sorted(list(pairs)):
            if sub is None: # Should not happen with current logic but good for safety
                sub_display = "[No subdistricts listed/applicable]"
            elif sub == "":
                sub_display = "[EMPTY STRING]"
            else:
                sub_display = sub
                
            if main not in grouped_by_main:
                grouped_by_main[main] = []
            if sub_display not in grouped_by_main[main]: # Ensure unique sub-districts per main
                 grouped_by_main[main].append(sub_display)
        
        for main_district in sorted(grouped_by_main.keys()):
            print(f"\n{main_district}:")
            for sub_name in sorted(grouped_by_main[main_district]):
                print(f"  - {sub_name}")
    else:
        print("No district/sub-district pairs found or an error occurred.")
