You are an expert at parsing Port Moller Test Fishery “Catch Update” PDFs.

Your task: **extract the daily catch-index table AND the overall Daily Catch Index value** and turn it into a single JSON object.

---

## 1  Report-level fields to capture
| JSON key                    | Description                                       | Format / Example         |
|-----------------------------|---------------------------------------------------|--------------------------|
| `report_date`               | The “Catch Update” date at the top of the PDF       | `YYYY-MM-DD` e.g. `2025-06-13` |
| `overall_daily_catch_index` | The final "Daily Catch Index" value, usually after an equals sign. | `56`                     |

---

## 2  Per-station fields to capture
| JSON key             | Description                                                  | Format / Example |
|----------------------|--------------------------------------------------------------|------------------|
| `station_code`       | Station label (even numbers S2 … S24)                        | `"S14"`          |
| `daily_catch_index`  | The numeric “Daily Catch Index” in that row. <br/>*Encoding rules:*<br/>• If the PDF shows “0” ➞ `0`  (not fished)<br/>• If the cell says “weather” ➞ `-1` | `87`, `0`, `-1` |

---

## 3  JSON output structure

```json
{
  "report_date": "2025-06-13",
  "overall_daily_catch_index": 56,
  "stations": [
    {"station_code": "S2",  "daily_catch_index": -1},
    {"station_code": "S4",  "daily_catch_index": -1},
    {"station_code": "S6",  "daily_catch_index": 6},
    ...
    {"station_code": "S24", "daily_catch_index": 15}
  ]
}
```
