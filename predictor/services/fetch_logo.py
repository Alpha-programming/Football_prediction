# import os
# import requests
#
# BASE_URL = "https://media.api-sports.io/football/leagues/"
#
# LEAGUES = [
#     {"id": 39, "name": "premier-league"},
#     {"id": 140, "name": "la-liga"},
#     {"id": 78, "name": "bundesliga"},
#     {"id": 135, "name": "serie-a"},
#     {"id": 61, "name": "ligue-1"},
#     {"id": 2, "name": "champions-league"},
#     {"id": 3, "name": "europa-league"},
# ]
#
# def fetch_logos():
#     output_dir = "static/images/leagues/"
#
#     if not os.path.exists(output_dir):
#         os.makedirs(output_dir)
#
#     for league in LEAGUES:
#         league_id = league["id"]
#         filename = f"{league['name']}.png"
#         filepath = os.path.join(output_dir, filename)
#
#         url = f"{BASE_URL}{league_id}.png"
#         print(f"Downloading {league['name']} → {url}")
#
#         response = requests.get(url)
#
#         if response.status_code == 200:
#             with open(filepath, "wb") as f:
#                 f.write(response.content)
#             print(f"Saved: {filepath}")
#         else:
#             print(f"Failed to download logo for {league['name']}")
#
# if __name__ == "__main__":
#     fetch_logos()
