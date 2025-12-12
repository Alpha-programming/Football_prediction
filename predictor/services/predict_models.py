import numpy as np
import pandas as pd
import tensorflow as tf

from django.db.models import Avg, Sum, F
from ..models import (
    League, Team, TeamStanding, TeamSeasonStats,
    Match, PredictedTeamStanding, MatchPrediction
)
from sklearn.preprocessing import StandardScaler


# ================================
#         Feature Helper
# ================================

def form_score(s):
    return sum({'W':3,'D':1,'L':0}.get(c,0) for c in s) if s else 0


def extract_team_features(team, season, league):
    stats = TeamSeasonStats.objects.filter(team=team, season=season, league=league).first()
    if not stats: return None


    return {
        "elo": stats.elo or 1500,
        "xg": stats.xg or 0,
        "xga": stats.xga or 0,
        "goals": stats.goals_scored or 0,
        "conceded": stats.goals_conceded or 0,
        "goal_diff": stats.goal_difference or 0,
        "points": stats.points or 0,
        "ppg": stats.ppg or 0,
        "form": form_score(stats.recent_form),
        "shots": stats.shots_per_game or 0,
        "shot_target": stats.shots_on_target_per_game or 0,
        "poss": stats.possession_avg or 0,
    }


# ================================
#      MATCH RESULT MODEL
# ================================

def build_match_model(input_dim):
    return tf.keras.Sequential([
        tf.keras.layers.Dense(128, activation='relu', input_shape=(input_dim,)),
        tf.keras.layers.Dense(256, activation='relu'),
        tf.keras.layers.Dropout(0.3),
        tf.keras.layers.Dense(128, activation='relu'),
        tf.keras.layers.Dense(64, activation='relu'),
        tf.keras.layers.Dense(3, activation='softmax')  # 0-away,1-draw,2-home
    ])


def train_match_model(season, league_id):
    league = League.objects.get(api_id=league_id)

    matches = Match.objects.filter(season=season, league=league, status="FT")

    # detect number of features dynamically
    sample_team = Team.objects.filter(season_stats__season=season, season_stats__league=league).first()
    base_features = list(extract_team_features(sample_team, season, league).keys())
    feature_cols = [f"h_{f}" for f in base_features] + [f"a_{f}" for f in base_features]
    input_dim = len(feature_cols)

    rows = []
    for m in matches:
        h = extract_team_features(m.home_team, season, league)
        a = extract_team_features(m.away_team, season, league)
        if not h or not a:
            continue

        # match result label
        if m.home_goals > m.away_goals: result = 2     # home win
        elif m.home_goals < m.away_goals: result = 0   # away win
        else: result = 1                               # draw

        row = {f"h_{k}":v for k,v in h.items()} | {f"a_{k}":v for k,v in a.items()} | {"result":result}
        rows.append(row)

    # ==========================================
    # ⚠ Case: No finished matches → fallback
    # ==========================================
    if not rows:
        print("⚠ No finished matches found → using fallback draw-biased model.")

        # simple model solely to run predictions
        model = tf.keras.Sequential([
            tf.keras.layers.Dense(32, activation="relu", input_shape=(input_dim,)),
            tf.keras.layers.Dense(3, activation="softmax")
        ])
        model.compile(optimizer='adam', loss='sparse_categorical_crossentropy')

        scaler = StandardScaler()
        scaler.mean_ = np.zeros(input_dim)
        scaler.scale_ = np.ones(input_dim)

        return model, feature_cols, scaler

    # ==========================================
    # Real training
    # ==========================================
    df = pd.DataFrame(rows)

    X = df[feature_cols].values
    y = df["result"].values

    scaler = StandardScaler()
    X = scaler.fit_transform(X)

    model = tf.keras.Sequential([
        tf.keras.layers.Dense(128, activation='relu', input_shape=(input_dim,)),
        tf.keras.layers.Dense(64, activation='relu'),
        tf.keras.layers.Dense(3, activation='softmax')
    ])
    model.compile(optimizer='adam', loss='sparse_categorical_crossentropy', metrics=['accuracy'])
    model.fit(X, y, epochs=50, batch_size=16, verbose=0)

    return model, feature_cols, scaler

def predict_single_match_result(model, cols, match, season, league, scaler):
    h = extract_team_features(match.home_team, season, league)
    a = extract_team_features(match.away_team, season, league)
    if not h or not a: return None

    row = {f"h_{k}":v for k,v in h.items()} | {f"a_{k}":v for k,v in a.items()}
    X = pd.DataFrame([row])[cols].values
    X = scaler.transform(X)

    pred = model.predict(X, verbose=0)[0]
    return np.argmax(pred), pred  # 0-away,1-draw,2-home


# ================================
#   FULL SEASON SIMULATION (🔥 NEW)
# ================================

def predict_full_season(season, league_id):
    league = League.objects.get(api_id=league_id)

    # Train match model once
    model, cols, scaler = train_match_model(season, league_id)

    # Load current standings
    table = { s.team_id: s.points for s in
              TeamStanding.objects.filter(league=league, season=season) }

    # Remaining fixtures
    future_games = Match.objects.filter(
        league=league, season=season
    ).exclude(status__in=["FT", "AET", "PEN"])

    standings = TeamStanding.objects.filter(league=league, season=season)

    table = {s.team_id: s.points for s in standings}

    goals_for = {s.team_id: s.goals_scored for s in standings}
    goals_against = {s.team_id: s.goals_conceded for s in standings}


    for match in future_games:
        result, prob = predict_single_match_result(model, cols, match, season, league, scaler)
        team_confidence = round(float(max(prob)) * 100, 2)

        # use xG as goal estimate
        home_stats = extract_team_features(match.home_team, season, league)
        away_stats = extract_team_features(match.away_team, season, league)

        # Convert season stats → per match estimate
        # detect matches played
        home_matches = Match.objects.filter(season=season, league=league).filter(
            home_team=match.home_team, status="FT"
        ).count() + Match.objects.filter(season=season, league=league).filter(
            away_team=match.home_team, status="FT"
        ).count()

        away_matches = Match.objects.filter(season=season, league=league).filter(
            home_team=match.away_team, status="FT"
        ).count() + Match.objects.filter(season=season, league=league).filter(
            away_team=match.away_team, status="FT"
        ).count()

        home_matches = home_matches or 1
        away_matches = away_matches or 1

        # Realistic per-game goal expectation
        home_gpm = home_stats["goals"] / home_matches
        away_gpm = away_stats["goals"] / away_matches

        home_gca = home_stats["conceded"] / home_matches
        away_gca = away_stats["conceded"] / away_matches

        # Expected score for match = avg(attack vs defense)
        h_xg = (home_gpm + away_gca) / 2
        a_xg = (away_gpm + home_gca) / 2

        if result == 2:  # home win
            table[match.home_team.id] += 3
            goals_for[match.home_team.id] += round(np.random.normal(h_xg + 0.6, 0.9))  # add slight variation
            goals_against[match.home_team.id] += round(np.random.normal(a_xg, 0.7))
            goals_for[match.away_team.id] += round(np.random.normal(a_xg, 0.5))
            goals_against[match.away_team.id] += round(np.random.normal(h_xg + 0.6, 0.9))

        elif result == 1:  # draw
            gf = ga = np.random.choice([0, 1, 1, 2])  # realistic 0-0/1-1/2-2 draws
            table[match.home_team.id] += 1;
            table[match.away_team.id] += 1
            goals_for[match.home_team.id] += gf;
            goals_against[match.home_team.id] += ga
            goals_for[match.away_team.id] += ga;
            goals_against[match.away_team.id] += gf

        else:  # away win
            table[match.away_team.id] += 3
            goals_for[match.away_team.id] += round(np.random.normal(a_xg + 0.6, 0.8))
            goals_against[match.away_team.id] += round(np.random.normal(h_xg, 0.7))
            goals_for[match.home_team.id] += round(np.random.normal(h_xg, 0.7))
            goals_against[match.home_team.id] += round(np.random.normal(a_xg + 0.6, 0.8))

    final_table = sorted(table.items(), key=lambda x: x[1], reverse=True)

    PredictedTeamStanding.objects.filter(league=league).delete()
    result_export = []

    for pos,(team_id, pts) in enumerate(final_table, start=1):
        team = Team.objects.get(id=team_id)
        PredictedTeamStanding.objects.create(
            league=league, team=team,
            predicted_points=pts,
            predicted_position=pos,
            predicted_goals_scored=goals_for[team_id],
            predicted_goals_conceded=goals_against[team_id],
            confidence=team_confidence,
            model_used="Match-Simulation TF"
        )
        result_export.append((team.name, pts))

    return result_export

# def predict_full_season(season, league_id):
#     matches = Match.objects.filter(season=season, league_id=league_id)
#
#     # Collect all teams from both home and away sides
#     all_teams = set(matches.values_list("home_team_id", flat=True)) | set(matches.values_list("away_team_id", flat=True))
#
#     league = League.objects.get(api_id=league_id)
#     model, cols, scaler = train_match_model(season, league_id)
#
#     # Initialize points table with 0 for every team
#     table = {team_id: 0 for team_id in all_teams}
#
#     for match in matches:
#         result, _ = predict_single_match_result(model, cols, match, season, league, scaler)
#         if result == 2:   # home win
#             table[match.home_team_id] += 3
#         elif result == 1: # draw
#             table[match.home_team_id] += 1
#             table[match.away_team_id] += 1
#         else:             # away win
#             table[match.away_team_id] += 3

    # # Return sorted table
    # final_table = sorted(table.items(), key=lambda x: x[1], reverse=True)
    # return [(Team.objects.get(id=t).name, pts) for t, pts in final_table]
    #

# ================================
#  USE THIS FUNCTION IN VIEW
# ================================

def predict_standings_tf(season, league_id):
    """Final function for your Django View"""
    return predict_full_season(season, league_id)




# # ================================
# #     2) MATCH RESULT PREDICTOR
# # ================================
#
# def build_match_classifier(input_dim):
#     model = tf.keras.Sequential([
#         tf.keras.layers.Dense(128,activation='relu',input_shape=(input_dim,)),
#         tf.keras.layers.Dense(256,activation='relu'),
#         tf.keras.layers.Dropout(0.3),
#         tf.keras.layers.Dense(128,activation='relu'),
#         tf.keras.layers.Dense(3,activation='softmax')
#     ])
#     model.compile(optimizer='adam',loss='categorical_crossentropy',metrics=['accuracy'])
#     return model
#
#
# def train_match_model(season, league_id):
#     league = League.objects.get(api_id=league_id)
#
#     matches = Match.objects.filter(season=season, league_id=league.id, status="Finished")
#
#     rows = []
#     for m in matches:
#         h = extract_team_features(m.home_team,season,league)
#         a = extract_team_features(m.away_team,season,league)
#         if h and a:
#             r = {f"h_{k}":v for k,v in h.items()}|{f"a_{k}":v for k,v in a.items()}
#             r["result"] = 2 if m.home_goals>m.away_goals else (1 if m.home_goals==m.away_goals else 0)
#             rows.append(r)
#
#     df = pd.DataFrame(rows)
#     X, y = df.drop("result",axis=1).values, tf.keras.utils.to_categorical(df["result"],3)
#
#     model = build_match_classifier(X.shape[1])
#     model.fit(X,y,epochs=80,batch_size=16,verbose=0)
#
#     return model, df.drop("result",axis=1).columns.tolist()
#
#
# def predict_match_tf(match_id, season, league_id):
#     league = League.objects.get(api_id=league_id)
#     model, cols = train_match_model(season, league_id)
#
#     match = Match.objects.get(id=match_id)
#     h = extract_team_features(match.home_team,season,league)
#     a = extract_team_features(match.away_team,season,league)
#
#     row = {f"h_{k}":v for k,v in h.items()}|{f"a_{k}":v for k,v in a.items()}
#     X = pd.DataFrame([row])[cols].values
#
#     pred = model.predict(X)[0]
#
#     MatchPrediction.objects.create(
#         match=match,
#         win_probability_home=float(pred[2]),
#         win_probability_draw=float(pred[1]),
#         win_probability_away=float(pred[0]),
#         predicted_home_goals=h["xg"],
#         predicted_away_goals=a["xga"],
#         model_used="TensorFlow"
#     )
#
#     return {
#         "home_win":float(pred[2]),
#         "draw":float(pred[1]),
#         "away_win":float(pred[0])
#     }
