import json
import re
import time
import pandas as pd
import requests
from bs4 import BeautifulSoup

CSV_FILE = "Player List - All Players.csv"
OUTPUT_FILE = "players.json"

df = pd.read_csv(CSV_FILE)

headers = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36",
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/webp,*/*;q=0.8",
    "Accept-Language": "en-US,en;q=0.5",
}

def extract_fide_ratings(html_content):
    soup = BeautifulSoup(html_content, "html.parser")
    ratings = {"std": "Unrated", "rapid": "Unrated", "blitz": "Unrated"}

    # FIDE DOM uses specific classes: 'profile-standart', 'profile-rapid', 'profile-blitz'
    time_controls = [
        ("std", "profile-standart"),
        ("rapid", "profile-rapid"),
        ("blitz", "profile-blitz")
    ]

    for tc_key, class_name in time_controls:
        # Find container matching the class name
        container = soup.find("div", class_=lambda c: c and class_name in c)
        
        if container:
            p_tag = container.find("p")
            if p_tag:
                val_str = p_tag.get_text(strip=True)
                if val_str.isdigit():
                    ratings[tc_key] = int(val_str)

    # Regex fallback if BeautifulSoup encounters malformed markup
    if ratings["std"] == "Unrated":
        m = re.search(r'profile-standart[^>]*>.*?<p[^>]*>(.*?)</p>', html_content, re.DOTALL | re.IGNORECASE)
        if m and m.group(1).strip().isdigit():
            ratings["std"] = int(m.group(1).strip())

    if ratings["rapid"] == "Unrated":
        m = re.search(r'profile-rapid[^>]*>.*?<p[^>]*>(.*?)</p>', html_content, re.DOTALL | re.IGNORECASE)
        if m and m.group(1).strip().isdigit():
            ratings["rapid"] = int(m.group(1).strip())

    if ratings["blitz"] == "Unrated":
        m = re.search(r'profile-blitz[^>]*>.*?<p[^>]*>(.*?)</p>', html_content, re.DOTALL | re.IGNORECASE)
        if m and m.group(1).strip().isdigit():
            ratings["blitz"] = int(m.group(1).strip())

    return ratings["std"], ratings["rapid"], ratings["blitz"]

players_data = []

print(f"🚀 Processing {len(df)} players from CSV...\n")

for idx, row in df.iterrows():
    name = str(row["Name"]).strip()
    raw_fide_id = row["FideID"]

    if pd.isna(raw_fide_id):
        players_data.append({
            "name": name,
            "fide_id": None,
            "std": "Unrated",
            "rapid": "Unrated",
            "blitz": "Unrated"
        })
        print(f"[{idx+1}/{len(df)}] ⚠️ {name} — No FIDE ID")
        continue

    fide_id = int(raw_fide_id)
    url = f"https://ratings.fide.com/profile/{fide_id}"

    try:
        res = requests.get(url, headers=headers, timeout=10)
        if res.status_code == 200:
            std, rapid, blitz = extract_fide_ratings(res.text)
            print(f"[{idx+1}/{len(df)}] ✓ {name} ({fide_id}) | Std: {std} | Rapid: {rapid} | Blitz: {blitz}")
            players_data.append({
                "name": name,
                "fide_id": fide_id,
                "std": std,
                "rapid": rapid,
                "blitz": blitz
            })
        else:
            print(f"[{idx+1}/{len(df)}] ✗ HTTP {res.status_code} for {fide_id}")
            players_data.append({"name": name, "fide_id": fide_id, "std": "Unrated", "rapid": "Unrated", "blitz": "Unrated"})
    except Exception as e:
        print(f"[{idx+1}/{len(df)}] ✗ Error: {e}")
        players_data.append({"name": name, "fide_id": fide_id, "std": "Unrated", "rapid": "Unrated", "blitz": "Unrated"})

    time.sleep(0.3)

with open(OUTPUT_FILE, "w", encoding="utf-8") as f:
    json.dump(players_data, f, indent=2)

print(f"\n🎉 Finished! Saved accurate rating data to {OUTPUT_FILE}")