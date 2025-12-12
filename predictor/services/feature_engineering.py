# predictor/services/feature_engineering.py
from datetime import timedelta
import numpy as np
from django.db.models import Q
from predictor.models import TeamSeasonStats, Match

def recent_form_to_score(form: str):
    if not form:
        return 0
    score = 0
    for ch in form[-5:]:
        if ch == "W":
            score += 3
        elif ch == "D":
            score += 1
    return score

def safe(v, default=0.0):
    return default if v is None else v

def build_features_for_season(league, season):
    """
    Returns tuple (X, stats_list) where:
      - X: numpy array [n_teams x n_features]
      - stats_list: ordered list of TeamSeasonStats objects corresponding to rows
    This function ensures FEATURE COUNT CONSISTENCY and fills missing values.
    """
    stats_qs = TeamSeasonStats.objects.filter(league=league, season=season).order_by('team__id')
    rows = []
    stats_list = []
    for s in stats_qs:
        # Basic numeric safe features
        features = [
            safe(s.matches_played, 0),
            safe(s.points, 0),
            safe(s.goals_scored, 0),
            safe(s.goals_conceded, 0),
            safe(s.goal_difference, 0),
            safe(s.xg, 0.0),
            safe(s.xga, 0.0),
            safe(s.elo, 1500.0),
            safe(s.shots_per_game, 0.0),
            safe(s.shots_on_target_per_game, 0.0),
            safe(s.possession_avg, 0.0),
            recent_form_to_score(s.recent_form),
        ]

        # Guarantee length
        if len(features) != 12:
            raise RuntimeError("Feature length mismatch")

        rows.append(features)
        stats_list.append(s)

    if not rows:
        return np.empty((0,12), dtype=float), []

    return np.array(rows, dtype=float), stats_list
