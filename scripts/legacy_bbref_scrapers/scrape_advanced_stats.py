import os
import time
from bs4 import BeautifulSoup
from selenium import webdriver
import pandas as pd
from io import StringIO
from datetime import datetime

html_dir = r"C:\Users\vuyyu\Desktop\MVP_Predictor\data\raw\basketball_reference\advanced_player_stats"
csv_path = r"C:\Users\vuyyu\Desktop\MVP_Predictor\data\processed\historical\advanced_player_stats.csv"

os.makedirs(html_dir, exist_ok=True)
os.makedirs(os.path.dirname(csv_path), exist_ok=True)

current_year = datetime.now().year

years = list(range(1991, current_year + 1))
url_start = "https://www.basketball-reference.com/leagues/NBA_{}_advanced.html"
driver = webdriver.Chrome()

for year in years:
    file_path = os.path.join(html_dir, f"{year}.html")
    
    if os.path.exists(file_path):
        print(f"HTML for {year} already exists. Skipping download.")
        continue
        
    print(f"Downloading data for {year}...")
    url = url_start.format(year)
    
    try:
        driver.get(url)
        driver.execute_script("window.scrollTo(1, 10000)")
        time.sleep(10)
        
        with open(file_path, "w", encoding="utf-8") as f:
            f.write(driver.page_source)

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
        soup.find('tr', class_="thead").decompose()
        player_table = soup.find_all(id="div_advanced")[0]
        player_df = pd.read_html(StringIO(str(player_table)))[0]
        player_df["Year"] = year
        dfs.append(player_df)

    except Exception as e:
        print(f"Error parsing data for year {year}: {e}")

if dfs:
    players = pd.concat(dfs, ignore_index=True)
    players.to_csv(csv_path, index=False)
    print(f"Successfully saved combined data to {csv_path}")
else:
    print("No data was parsed.")