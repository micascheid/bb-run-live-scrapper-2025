import requests
import xml.etree.ElementTree as ET
import os
import time
from urllib.parse import urljoin

# Create a session object to maintain cookies
session = requests.Session()

# URL of the RSS feed
base_url = 'https://www.adfg.alaska.gov'
rss_url = urljoin(base_url, '/static/applications/web/rss/bristolSalmon.xml')

# Headers to mimic a real browser
headers = {
    'User-Agent': 'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36',
    'Accept': 'application/xml,application/xhtml+xml,text/xml;q=0.9,text/html;q=0.8,*/*;q=0.5',
    'Accept-Language': 'en-US,en;q=0.5',
    'Accept-Encoding': 'gzip, deflate, br',
    'Connection': 'keep-alive',
    'Upgrade-Insecure-Requests': '1',
    'Sec-Fetch-Dest': 'document',
    'Sec-Fetch-Mode': 'navigate',
    'Sec-Fetch-Site': 'none',
    'Sec-Fetch-User': '?1',
    'Cache-Control': 'max-age=0',
    'Referer': base_url
}

# First, visit the main page to get cookies
print("Visiting main page...")
session.get(base_url, headers=headers)
time.sleep(2)  # Add a small delay to mimic human behavior

# Now fetch the RSS feed
print("Fetching RSS feed...")
response = session.get(rss_url, headers=headers)

# Debug: Print response content and status code
print(f"Status Code: {response.status_code}")
print("Response Content:")
print(response.text[:500])  # Print first 500 characters

# Try to parse the XML
try:
    root = ET.fromstring(response.content)
except ET.ParseError as e:
    print(f"\nXML Parse Error: {e}")
    print("This might be because:")
    print("1. The response is not valid XML")
    print("2. The response might be HTML instead of XML")
    print("3. There might be encoding issues")
    exit(1)

# Namespace dictionary to handle XML namespaces
namespaces = {'atom': 'http://www.w3.org/2005/Atom'}

# Directory to save PDFs
save_dir = 'adfg_pdfs'
os.makedirs(save_dir, exist_ok=True)

# Iterate over each item in the RSS feed
for item in root.findall('.//item'):
    # Find the link to the PDF
    link = item.find('link').text
    if link.endswith('.pdf'):
        pdf_url = link
        pdf_name = pdf_url.split('/')[-1]
        pdf_path = os.path.join(save_dir, pdf_name)
        
        # Download the PDF with the same session
        print(f"Downloading: {pdf_name}")
        pdf_response = session.get(pdf_url, headers=headers)
        if pdf_response.status_code == 200:
            with open(pdf_path, 'wb') as pdf_file:
                pdf_file.write(pdf_response.content)
            print(f'Successfully downloaded: {pdf_name}')
        else:
            print(f'Failed to download {pdf_name}: Status code {pdf_response.status_code}')
        time.sleep(1)  # Add a small delay between downloads