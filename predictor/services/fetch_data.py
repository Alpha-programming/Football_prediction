import requests
import os
from datetime import datetime
from django.db.models import Q
from dotenv import load_dotenv
from ..models import League, Team, TeamStanding, Match, TeamSeasonStats

load_dotenv()

API_KEY = os.getenv("FOOTBALL_API_KEY")
HEADERS = {"x-apisports-key": API_KEY}
BASE_URL = "https://v3.football.api-sports.io"

# ---------------- Helper functions ----------------
def _safe_get(d, *path, default=None):
    try:
        v = d
        for p in path:
            v = v[p]
        return v
    except Exception:
        return default

def _to_float(val, default=0.0):
    try:
        if val is None:
            return default
        return float(val)
    except Exception:
        return default

def _extract_match_stats(stats_response, home_id, away_id):
    """
    Extract all relevant stats from /fixtures/statistics response
    """
    # Default values
    home_stats = {
        "shots": 0, "shots_on_target": 0, "xg": 0.0, "possession": 0.0,
        "yellow_cards": 0, "red_cards": 0, "total_passes": 0, "accurate_passes": 0
    }
    away_stats = home_stats.copy()

    if not stats_response:
        return home_stats, away_stats

    for entry in stats_response:
        team = entry.get("team", {}) or {}
        team_id = team.get("id")
        stats_dict = {s["type"].strip().lower(): s.get("value") for s in entry.get("statistics", []) or []}

        # Map stats
        mapped = {
            "shots": stats_dict.get("total shots") or 0,
            "shots_on_target": stats_dict.get("shots on goal") or 0,
            "xg": _to_float(stats_dict.get("expected_goals") or stats_dict.get("xg"), 0.0),
            "possession": _to_float(str(stats_dict.get("ball possession") or "0").replace("%", ""), 0.0),
            "yellow_cards": stats_dict.get("yellow cards") or 0,
            "red_cards": stats_dict.get("yed cards") or 0,
            "total_passes": stats_dict.get("total passes") or 0,
            "accurate_passes": stats_dict.get("passes accurate") or 0
        }


        if team_id == home_id:
            home_stats.update(mapped)
        elif team_id == away_id:
            away_stats.update(mapped)

    return home_stats, away_stats

# ---------------- API Fetch Functions ----------------
def fetch_fixture_statistics(fixture_id):
    """Return parsed 'response' list from /fixtures/statistics or None."""
    url = f"{BASE_URL}/fixtures/statistics"
    params = {"fixture": fixture_id}
    try:
        r = requests.get(url, headers=HEADERS, params=params, timeout=12)
        r.raise_for_status()
        data = r.json()
    except Exception as e:
        print(f"[ERROR] fetch_fixture_statistics({fixture_id}) -> {e}")
        return None

    return data.get("response")

def determine_expected_result(home, draw, away):
    """Return expected result label H/D/A based on lowest odds."""
    if home is None or draw is None or away is None:
        return None

    lowest = min(home, draw, away)

    if lowest == home:
        return "H"
    elif lowest == away:
        return "A"
    else:
        return "D"

def fetch_match_odds(fixture_id):
    """Fetch 1x2 odds for a match using API-Football /odds endpoint"""
    url = f"{BASE_URL}/odds"
    params = {"fixture": fixture_id}

    try:
        r = requests.get(url, headers=HEADERS, params=params, timeout=15)
        r.raise_for_status()
        data = r.json()
    except Exception as e:
        print(f"[ERROR] fetch_match_odds({fixture_id}) -> {e}")
        return None, None, None

    try:
        bookmakers = data["response"][0]["bookmakers"][0]["bets"]
        for bet in bookmakers:
            if bet["name"] == "Match Winner":     # 1X2 odds
                home = float(bet["values"][0]["odd"])
                draw = float(bet["values"][1]["odd"])
                away = float(bet["values"][2]["odd"])
                return home, draw, away
    except:
        pass

    return None, None, None

def fetch_teams(league_api_id, season=None):
    if not season:
        season = datetime.now().year

    url = f"{BASE_URL}/teams"
    params = {"league": league_api_id, "season": season}
    r = requests.get(url, headers=HEADERS, params=params, timeout=16)
    r.raise_for_status()
    data = r.json()
    if not data.get("response"):
        print("[WARN] fetch_teams: empty response", data)
        return False

    league = League.objects.get(api_id=league_api_id)
    for item in data["response"]:
        team_info = item.get("team", {})
        Team.objects.update_or_create(
            api_id=team_info.get("id"),
            defaults={"league": league, "name": team_info.get("name"), "logo": team_info.get("logo")}
        )
    print(f"[OK] Teams stored for league {league.name}")
    return True

def fetch_matches(league_api_id, season=None, fetch_stats=True, timezone="UTC"):
    if not season:
        season = datetime.now().year

    url = f"{BASE_URL}/fixtures"
    params = {"league": league_api_id, "season": season, "timezone": timezone}
    r = requests.get(url, headers=HEADERS, params=params, timeout=20)
    r.raise_for_status()
    data = r.json()
    if not data.get("response"):
        print("[WARN] fetch_matches: empty response", data)
        return False

    league = League.objects.get(api_id=league_api_id)

    for m in data["response"]:
        fixture = m.get("fixture", {}) or {}
        fixture_id = fixture.get("id")
        date_raw = fixture.get("date")
        date = date_raw.split("T")[0] if date_raw else None

        teams = m.get("teams", {}) or {}
        home_info = teams.get("home", {}) or {}
        away_info = teams.get("away", {}) or {}
        home_api_id = home_info.get("id")
        away_api_id = away_info.get("id")

        goals = m.get("goals", {}) or {}
        home_goals = goals.get("home")
        away_goals = goals.get("away")
        status = _safe_get(m, "fixture", "status", "short", default=None)

        try:
            home_team = Team.objects.get(api_id=home_api_id)
            away_team = Team.objects.get(api_id=away_api_id)
        except Team.DoesNotExist:
            print(f"[WARN] Team not found for fixture {fixture_id}: home={home_api_id} away={away_api_id}. Run fetch_teams first.")
            continue

        # Fetch detailed stats
        home_stats = away_stats = {}
        if fetch_stats and fixture_id:
            stats_resp = fetch_fixture_statistics(fixture_id)
            home_stats, away_stats = _extract_match_stats(stats_resp, home_api_id, away_api_id)

        home_odds, draw_odds, away_odds = fetch_match_odds(fixture_id)

        expected = determine_expected_result(home_odds, draw_odds, away_odds)

        # Update or create match
        Match.objects.update_or_create(
            league=league,
            season=season,
            home_team=home_team,
            away_team=away_team,
            date=date,
            defaults={
                "home_goals": home_goals,
                "away_goals": away_goals,
                "home_xg": home_stats.get("xg", 0.0),
                "away_xg": away_stats.get("xg", 0.0),
                "status": status,
                "home_odds": home_odds,
                "draw_odds": draw_odds,
                "away_odds": away_odds,
                "home_shots": home_stats.get("shots", 0),
                "away_shots": away_stats.get("shots", 0),
                "home_shots_on_target": home_stats.get("shots_on_target", 0),
                "away_shots_on_target": away_stats.get("shots_on_target", 0),
                "home_yellow_cards": home_stats.get("yellow_cards", 0),
                "away_yellow_cards": away_stats.get("yellow_cards", 0),
                "home_red_cards": home_stats.get("red_cards", 0),
                "away_red_cards": away_stats.get("red_cards", 0),
                "home_possession": home_stats.get("possession", 0.0),
                "away_possession": away_stats.get("possession", 0.0),
                "home_total_passes": home_stats.get("total_passes", 0),
                "away_total_passes": away_stats.get("total_passes", 0),
                "home_accurate_passes": home_stats.get("accurate_passes", 0),
                "away_accurate_passes": away_stats.get("accurate_passes", 0),
                "expected_result": expected,
            },
        )

        print(f"[MATCH] id={fixture_id} {home_team.name} vs {away_team.name} | goals={home_goals}-{away_goals} | xG={home_stats.get('xg',0)}-{away_stats.get('xg',0)} | status={status}")

    print(f"[OK] Fixtures stored for {league.name}")
    return True

def fetch_standings(league_id, season):
    url = f"{BASE_URL}/standings?league={league_id}&season={season}"
    response = requests.get(url, headers=HEADERS)
    data = response.json()
    if "response" not in data or not data["response"]:
        print("❌ No standings returned")
        return False

    standings = data["response"][0]["league"]["standings"][0]
    league = League.objects.get(api_id=league_id)
    TeamStanding.objects.filter(league=league).delete()

    for row in standings:
        team_id = row["team"]["id"]
        team_name = row["team"]["name"]
        points = row["points"]
        goals_for = row["all"]["goals"]["for"]
        goals_against = row["all"]["goals"]["against"]
        position = row["rank"]
        matches_played = row["all"]["played"]

        team_obj, _ = Team.objects.get_or_create(
            api_id=team_id,
            league=league,
            defaults={"name": team_name, "logo": row["team"]["logo"]},
        )

        TeamStanding.objects.create(
            league=league,
            team=team_obj,
            position=position,
            goals_scored=goals_for,
            goals_conceded=goals_against,
            points=points,
            matches=matches_played
        )

    print("✅ Standings saved successfully.")
    return True

def compute_team_stats(league_api_id, season=None, k_factor=20):
    if not season:
        season = datetime.now().year
    league = League.objects.get(api_id=league_api_id)

    matches = Match.objects.filter(league=league, season=season)

    # ---- Calculate ELO first exactly like you did ----
    elo = {t.api_id:1500 for t in league.teams.all()}

    def exp_score(a,b): return 1/(1+10**((b-a)/400))

    for m in matches.exclude(home_goals__isnull=True, away_goals__isnull=True):
        A,B = m.home_team.api_id, m.away_team.api_id
        Ea,Eb=exp_score(elo[A],elo[B]),exp_score(elo[B],elo[A])
        Sa,Sb=(1,0) if m.home_goals>m.away_goals else (0,1) if m.away_goals>m.home_goals else (0.5,0.5)
        elo[A]+=k_factor*(Sa-Ea)
        elo[B]+=k_factor*(Sb-Eb)

    # ---- Build stats per team ----
    for team in league.teams.all():
        team_matches = matches.filter(Q(home_team=team)|Q(away_team=team))
        finished = team_matches.exclude(home_goals=None, away_goals=None)

        mp = finished.count()
        wins = draws = losses = goals_for = goals_against = 0
        xg = xga = shots = shots_on_target = possession = yc = rc = 0
        clean_sheets = failed_to_score = 0
        form = []

        for m in finished:
            home = (m.home_team == team)
            gf = m.home_goals if home else m.away_goals
            ga = m.away_goals if home else m.home_goals

            goals_for += gf or 0
            goals_against += ga or 0
            xg += m.home_xg if home else m.away_xg
            xga += m.away_xg if home else m.home_xg
            shots += m.home_shots if home else m.away_shots
            shots_on_target += m.home_shots_on_target if home else m.away_shots_on_target
            possession += m.home_possession if home else m.away_possession

            yc += m.home_yellow_cards if home else m.away_yellow_cards
            rc += m.home_red_cards if home else m.away_red_cards

            # results
            if gf>ga: wins += 1; form.append("W")
            elif gf==ga: draws += 1; form.append("D")
            else: losses += 1; form.append("L")

            if ga==0: clean_sheets+=1
            if gf==0: failed_to_score+=1

        points = wins*3 + draws
        gdiff = goals_for-goals_against
        ppg = round(points/mp,2) if mp>0 else 0

        # Per game averages
        spg = shots/mp if mp>0 else 0
        sotpg = shots_on_target/mp if mp>0 else 0
        poss_avg = possession/mp if mp>0 else 0

        form_str = "".join(form[:5])
        form_score = sum([3 if x=="W" else 1 if x=="D" else 0 for x in form[:5]])

        TeamSeasonStats.objects.update_or_create(
            team=team, league=league, season=season,
            defaults={
                "matches_played": mp,
                "wins": wins, "draws": draws, "losses": losses,
                "goals_scored": goals_for, "goals_conceded": goals_against,
                "goal_difference": gdiff, "points": points, "ppg": ppg,
                "xg": round(xg,2), "xga": round(xga,2), "elo": round(elo.get(team.api_id,1500),2),
                "recent_form": form_str, "form_score": form_score,
                "shots_per_game": round(spg,2),
                "shots_on_target_per_game": round(sotpg,2),
                "possession_avg": round(poss_avg,1),
                "clean_sheets": clean_sheets,
                "failed_to_score": failed_to_score,
                "yellow_cards": yc,
                "red_cards": rc,
            }
        )

        print(f"[TEAM] {team.name}: {mp} MP | {points} pts | ELO {elo.get(team.api_id,1500):.1f}")

    print("✅ Team stats generated successfully")


def fetch_all_for_league(league_api_id, season=None, fetch_stats=True):
    if not season:
        season = datetime.now().year
    print(f"START pipeline league={league_api_id} season={season}")
    fetch_teams(league_api_id, season)
    fetch_matches(league_api_id, season, fetch_stats=fetch_stats)
    fetch_standings(league_api_id, season)
    compute_team_stats(league_api_id, season)
    print("✅ Pipeline finished.")
    return True
