import os
import requests
import time
from bs4 import BeautifulSoup
import pandas as pd
from io import StringIO
from datetime import datetime

# Define your directory paths
html_dir = r"C:\Users\vuyyu\Desktop\MVP_Predictor\data\raw\basketball_reference\mvp_votes"
csv_path = r"C:\Users\vuyyu\Desktop\MVP_Predictor\data\processed\historical\mvp_votes.csv"

# Ensure directories exist
os.makedirs(html_dir, exist_ok=True)
os.makedirs(os.path.dirname(csv_path), exist_ok=True)

current_year = datetime.now().year

years = list(range(1991, current_year + 1))
url_start = "https://www.basketball-reference.com/awards/awards_{}.html"

for year in years:
    file_path = os.path.join(html_dir, f"{year}.html")
    
    if os.path.exists(file_path):
        print(f"HTML for {year} already exists. Skipping download.")
        continue
        
    print(f"Downloading data for {year}...")
    url = url_start.format(year)
    
    try:
        data = requests.get(url)
        data.raise_for_status()
        
        with open(file_path, "w", encoding="utf-8") as f:
            f.write(data.text)
            
        time.sleep(15)
    except Exception as e:
        print(f"Error downloading {year}: {e}")

dfs = []

for year in years:
    file_path = os.path.join(html_dir, f"{year}.html")
    
    if not os.path.exists(file_path):
        print(f"Warning: HTML file for {year} not found. Skipping parsing.")
        continue
        
    with open(file_path, encoding="utf-8") as f:
        page = f.read()
    
    try:
        soup = BeautifulSoup(page, 'html.parser')
        
        over_header = soup.find('tr', class_="over_header")
        if over_header:
            over_header.decompose()
            
        mvp_table = soup.find_all(id="all_mvp")[0]
        mvp_df = pd.read_html(StringIO(str(mvp_table)))[0]
        mvp_df["Year"] = year
        dfs.append(mvp_df)
    except Exception as e:
        print(f"Error parsing data for year {year}: {e}")

if dfs:
    mvps = pd.concat(dfs, ignore_index=True)
    mvps.to_csv(csv_path, index=False)
    print(f"Successfully saved combined data to {csv_path}")
else:
    print("No data was parsed.")