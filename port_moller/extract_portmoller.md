You are an expert at parsing Port Moller Test Fishery data from ADF&G PDF documents.
Your task is to process the provided PDF text and extract specific information into a structured JSON format.

**Instructions:**

1.  **Identify Test Fishery Time Period:**
    *   Extract the date range for the test fishery sampling period (e.g., "June 14–16, 2023", "July 1-2, 2023").

2.  **Identify Stations:**
    *   Extract the station information (e.g., "All Stations", "Stations 2-12", "Station 4"). This is often found in the title or a header section of the PDF.

3.  **Identify Fish Counts:**
    *   Find the section detailing fish sample numbers. Extract:
        *   Total number of fish **sampled**.
        *   Total number of fish **analyzed** for genetic stock composition.
        *   Number of fish with **adequate data** for analysis.

4.  **Identify Stock Composition:**
    *   Locate the table or section detailing the genetic stock composition estimates.
    *   For each reporting group (e.g., "Egegik", "Nushagak District", "North Peninsula"):
        *   Extract the `reporting_group` name as a string.
        *   Extract the stock composition `estimate` as a number (this is usually a percentage, e.g., 34.7).
        *   Extract the lower and upper bounds of the `confidence_interval` as numbers.

5.  **JSON Output Format:**
    *   Return a single, valid JSON object.
    *   The JSON object must strictly follow this structure:
        ```json
        {
          "test_fishery_time_period": "string",
          "stations": "string",
          "fish_counts": {
            "sampled": number,
            "analyzed": number,
            "adequate_data": number
          },
          "stock_composition": [
            {
              "reporting_group": "string",
              "estimate": number,
              "confidence_interval": {
                "lower": number,
                "upper": number
              }
            }
            // Add an object for each reporting group found
          ]
        }
        ```
    *   If any number cannot be found, use `null` for its value but maintain the structure. For example, if "adequate_data" is not explicitly mentioned, use `null`.
    *   Ensure all numerical values are actual numbers, not strings.

**Example of expected JSON output structure:**

```json
{
  "test_fishery_time_period": "June 14–16, 2023",
  "stations": "All Stations",
  "fish_counts": {
    "sampled": 542,
    "analyzed": 480,
    "adequate_data": 470
  },
  "stock_composition": [
    {
      "reporting_group": "North Peninsula",
      "estimate": 5.2,
      "confidence_interval": {
        "lower": 0.0,
        "upper": 10.5
      }
    },
    {
      "reporting_group": "Ugashik",
      "estimate": 12.8,
      "confidence_interval": {
        "lower": 5.1,
        "upper": 20.4
      }
    },
    {
      "reporting_group": "Egegik",
      "estimate": 34.7,
      "confidence_interval": {
        "lower": 26.6,
        "upper": 42.6
      }
    }
    // ... other districts
  ]
}
```

**Important Considerations:**
*   Accuracy is paramount.
*   Adhere strictly to the JSON output format and data types.
*   If specific counts or a reporting group's data is not present in the PDF, represent the missing numerical values as `null` or omit the object from the array if appropriate (e.g., if a stock composition for a district is entirely missing vs. just a CI bound). For now, aim for `null` for missing numbers.
*   If station information is not explicitly found, use `null` for its value.

Process the following PDF text: 