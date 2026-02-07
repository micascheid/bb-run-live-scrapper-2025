import requests
import csv
from bs4 import BeautifulSoup


def scrape_bristol_bay_harvest_summary():
    url = "https://www.adfg.alaska.gov/index.cfm?adfg=commercialbyareabristolbay.harvestsummary"

    # Common browser-like user agent
    headers = {
        "User-Agent": (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) "
            "Chrome/98.0.4758.102 Safari/537.36"
        )
    }

    response = requests.get(url, headers=headers)
    if not response.ok:
        raise Exception(f"Error fetching data from {url}, status code: {response.status_code}")

    soup = BeautifulSoup(response.text, "html.parser")

    # Locate the heading that contains "Total Run Summary"
    target_heading = None
    for h in soup.find_all(["h2", "h3", "h4"]):
        if "Total Run Summary" in h.get_text():
            target_heading = h
            break

    if not target_heading:
        raise Exception("Could not find heading containing 'Total Run Summary'")

    # Find the next table after the heading
    table = target_heading.find_next("table")
    if not table:
        raise Exception("Could not find the table after 'Total Run Summary' heading")

    # Extract headers from the first row
    headers_list = []
    header_row = table.find("tr")
    for th in header_row.find_all(["th", "td"]):
        headers_list.append(th.get_text(strip=True))

    # Extract table rows
    data = []
    for row in table.find_all("tr")[1:]:  # skip header row
        cells = row.find_all(["td", "th"])
        if len(cells) == len(headers_list):
            row_data = {header: cell.get_text(strip=True) for header, cell in zip(headers_list, cells)}
            data.append(row_data)

    return headers_list, data


def export_to_csv(headers_list, data, filename="./downloads/TotalRun.csv"):
    with open(filename, mode="w", newline="", encoding="utf-8") as csvfile:
        writer = csv.DictWriter(csvfile, fieldnames=headers_list)
        writer.writeheader()
        writer.writerows(data)
    print(f"Data exported to {filename}")


if __name__ == "__main__":
    try:
        headers_list, summary_data = scrape_bristol_bay_harvest_summary()
        export_to_csv(headers_list, summary_data)
    except Exception as e:
        print("Scraping failed:", e)