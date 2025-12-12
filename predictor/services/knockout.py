"""
predictor/services/knockout.py

Full UCL-style knockout pipeline (Option A):
 - Playoffs (9-24) two-legged
 - Round of 16 two-legged (top8 vs playoff winners)
 - Quarterfinal two-legged
 - Semifinal two-legged
 - Final single-leg at neutral venue (ET + pens)
 - Persists scores, aggregates, decided_by, result_text and winners
"""

import random
import math
import numpy as np

from django.db import transaction

from ..models import (
    PredictedTeamStanding, KnockoutTournament, KnockoutRound,
    KnockoutPlayoff, KnockoutTie, Team, League
)

# ---------- Configuration ----------
DEFAULT_SEED = None  # set to e.g. 42 for reproducible results
# -----------------------------------

# ---------- Helpers ----------
def _prob_from_elo(elo_a, elo_b, home_adv=40):
    Ra = 10 ** (elo_a / 400.0)
    Rb = 10 ** (elo_b / 400.0)
    Ea = 1.0 / (1.0 + 10 ** ((elo_b - (elo_a + home_adv)) / 400.0))
    diff = abs((elo_a + home_adv) - elo_b)
    draw_factor = max(0.12, 0.40 * math.exp(-diff / 200.0))
    p_home = Ea * (1 - draw_factor)
    p_away = (1 - Ea) * (1 - draw_factor)
    p_draw = draw_factor
    s = p_home + p_draw + p_away
    return p_home / s, p_draw / s, p_away / s


def _simulate_single_leg(team_home_stats, team_away_stats, home=True):
    """
    Generate realistic football scores using Poisson based on xG.
    Scores will usually fall between 0–4, rarely 5–6.
    """
    home_xg = team_home_stats.get("xg", 1.2)
    away_xg = team_away_stats.get("xg", 1.0)

    # add realistic home advantage
    if home:
        home_xg *= 1.15
        away_xg *= 0.92

    # cap xG range (avoid extreme scoring distributions)
    home_xg = min(max(home_xg, 0.2), 3.0)
    away_xg = min(max(away_xg, 0.2), 2.6)

    # sample goals from Poisson distribution
    h_goals = int(np.random.poisson(home_xg))
    a_goals = int(np.random.poisson(away_xg))

    # safety cap (rarely needed)
    h_goals = min(h_goals, 6)
    a_goals = min(a_goals, 6)

    return h_goals, a_goals


def _decide_two_leg_winner(leg1, leg2):
    """
    Decide winner of a two-leg knockout tie under NEW UCL rules:
      - No away goals (aggregate only)
      - If aggregate tied -> Extra Time -> Penalties
    Inputs:
      leg1 = (team1_home_goals, team2_away_goals)
      leg2 = (team2_home_goals, team1_away_goals)
    Returns: dict with keys:
      - winner: "team1" or "team2"
      - agg: (t1_total, t2_total) AFTER ET if happened
      - decided_by: "agg" | "extra_time" | "penalties"
      - et: (et1_goals, et2_goals) (0,0 if no ET)
      - pens: (pens1, pens2) or (None,None) if not penalties
    """
    # aggregate totals (team1: leg1[0] + leg2[1], team2: leg1[1] + leg2[0])
    t1_total = leg1[0] + leg2[1]
    t2_total = leg1[1] + leg2[0]

    # If aggregate decides
    if t1_total > t2_total:
        return {"winner": "team1", "agg": (t1_total, t2_total), "decided_by": "agg", "et": (0, 0), "pens": (None, None)}
    if t2_total > t1_total:
        return {"winner": "team2", "agg": (t1_total, t2_total), "decided_by": "agg", "et": (0, 0), "pens": (None, None)}

    # aggregate tied -> extra time (simulate small scoring during ET)
    et1 = int(np.random.poisson(0.35))  # small chance
    et2 = int(np.random.poisson(0.35))

    if et1 != et2:
        agg1 = t1_total + et1
        agg2 = t2_total + et2
        winner = "team1" if agg1 > agg2 else "team2"
        return {"winner": winner, "agg": (agg1, agg2), "decided_by": "extra_time", "et": (et1, et2), "pens": (None, None)}

    # still tied -> penalties
    # simulate penalties with some randomness but not full shootout model
    pens1 = int(np.random.randint(3, 7))
    pens2 = int(np.random.randint(3, 7))
    while pens1 == pens2:
        pens1 = int(np.random.randint(3, 7))
        pens2 = int(np.random.randint(3, 7))

    winner = "team1" if pens1 > pens2 else "team2"
    # agg reported includes ET (which were zero here)
    return {"winner": winner, "agg": (t1_total + et1, t2_total + et2), "decided_by": "penalties", "et": (et1, et2), "pens": (pens1, pens2)}


def _simulate_penalties(team1_id, team2_id, elo1, elo2):
    """
    More Elo-influenced penalty simulation returning index 1 or 2.
    Not used by the dict-based helper but kept available for other uses.
    """
    base = 0.5 + (elo1 - elo2) / 400.0 * 0.06
    p1 = max(0.3, min(0.7, base))
    return 1 if random.random() < p1 else 2


def _team_stats_for_sim(team: Team, season, league):
    """Return team stats dict for simulation (elo, xg, etc.)"""
    tstats = team.season_stats.filter(season=season, league=league).first()
    if tstats:
        # fallback xg from goals/matches if xg is zero/None
        xg_val = float(max(0.4, tstats.xg or (tstats.goals_scored / max(1, (tstats.matches_played or 1)))))
        return {
            "elo": float(tstats.elo or 1500),
            "xg": xg_val,
            "goals": int(tstats.goals_scored or 0),
            "conceded": int(tstats.goals_conceded or 0),
            "ppg": float(tstats.ppg or 0),
        }
    pts = PredictedTeamStanding.objects.filter(team=team, league=league).first()
    if pts:
        guessed_xg = float(max(0.4, (pts.predicted_goals_scored or 1) / 38.0))
        return {"elo": 1500.0, "xg": guessed_xg, "goals": int(pts.predicted_goals_scored or 0),
                "conceded": int(pts.predicted_goals_conceded or 0), "ppg": 0.0}
    # default fallback
    return {"elo": 1500.0, "xg": 1.05, "goals": 0, "conceded": 0, "ppg": 0.0}


# -------------------------------


# ---------- Core pipeline functions ----------
@transaction.atomic
def generate_ucl_format(season, league_id, tournament_name="UEFA Champions League"):
    """Create tournament + playoffs (9-24) and empty knockout rounds."""
    if DEFAULT_SEED is not None:
        random.seed(DEFAULT_SEED); np.random.seed(DEFAULT_SEED)

    # league: accept either model id or api_id
    league = None
    if isinstance(league_id, int) and League.objects.filter(id=league_id).exists():
        league = League.objects.get(api_id=league_id)
    else:
        league = League.objects.get(api_id=league_id)

    standings = list(PredictedTeamStanding.objects.filter(league=league).order_by("predicted_position")[:36])

    if len(standings) < 36:
        return None, f"Need 36 teams, only {len(standings)} found."

    tournament = KnockoutTournament.objects.create(name=tournament_name, season=season, league=league)

    top8 = [s.team for s in standings[:8]]
    play_teams = [s.team for s in standings[8:24]]  # 16 teams: ranks 9..24

    # Playoff pairings (9 vs 24, 10 vs 23, ...)
    for i in range(8):
        a = play_teams[i]
        b = play_teams[-(i + 1)]
        KnockoutPlayoff.objects.create(tournament=tournament, team1=a, team2=b)

    # create rounds (R16, QF, SF, Final)
    for order, name in [(1, "Round of 16"), (2, "Quarter Final"), (3, "Semi Final"), (4, "Final")]:
        KnockoutRound.objects.create(tournament=tournament, name=name, order=order)

    return tournament, "Tournament & playoffs created"


def simulate_playoffs(tournament_id, season, deterministic_seed=None):
    """Simulate all KnockoutPlayoff two-legged ties, save leg scores and winners."""
    if deterministic_seed is not None:
        random.seed(deterministic_seed); np.random.seed(deterministic_seed)
    elif DEFAULT_SEED is not None:
        random.seed(DEFAULT_SEED); np.random.seed(DEFAULT_SEED)

    tournament = KnockoutTournament.objects.get(id=tournament_id)
    playoffs = list(KnockoutPlayoff.objects.filter(tournament=tournament).order_by("id"))

    winners = []
    for po in playoffs:
        t1 = po.team1
        t2 = po.team2
        s1 = _team_stats_for_sim(t1, season, tournament.league)
        s2 = _team_stats_for_sim(t2, season, tournament.league)

        # leg1: t1 home
        l1h, l1a = _simulate_single_leg(s1, s2, home=True)
        # leg2: t2 home
        l2h, l2a = _simulate_single_leg(s2, s1, home=True)

        # decide using the dict-returning helper
        result = _decide_two_leg_winner((l1h, l1a), (l2h, l2a))

        # if penalties decision returned, treat winner accordingly (helper already did)
        winner = t1 if result["winner"] == "team1" else t2
        decided_by = result["decided_by"]
        agg1, agg2 = result["agg"]

        # Save fields
        po.leg1_home_goals = l1h
        po.leg1_away_goals = l1a
        po.leg2_home_goals = l2h
        po.leg2_away_goals = l2a
        po.agg_team1 = agg1
        po.agg_team2 = agg2
        po.winner = winner
        po.decided_by = decided_by
        # include ET and pen details if present
        if decided_by == "extra_time":
            et1, et2 = result["et"]
            po.result_text = f"Leg1: {t1.name} {l1h}-{l1a} {t2.name} | Leg2: {t2.name} {l2h}-{l2a} {t1.name} | ET: {et1}-{et2} | Agg: {agg1}-{agg2} → Winner: {winner.name} ({decided_by})"
        elif decided_by == "penalties":
            pens1, pens2 = result["pens"]
            po.result_text = f"Leg1: {t1.name} {l1h}-{l1a} {t2.name} | Leg2: {t2.name} {l2h}-{l2a} {t1.name} | Agg: {agg1}-{agg2} | Pens: {pens1}-{pens2} → Winner: {winner.name} ({decided_by})"
        else:
            po.result_text = f"Leg1: {t1.name} {l1h}-{l1a} {t2.name} | Leg2: {t2.name} {l2h}-{l2a} {t1.name} | Agg: {agg1}-{agg2} → Winner: {winner.name} ({decided_by})"

        po.status = "FINISHED"
        po.save()

        winners.append(winner)

    return winners


@transaction.atomic
def build_round_of_16_from_playoffs(tournament_id, season):
    """
    Create Round of 16 ties: top8 vs playoff winners (pair by order).
    We'll create ties with status PENDING so the simulator picks them up.
    """
    tournament = KnockoutTournament.objects.get(id=tournament_id)
    league = tournament.league

    top8_qs = PredictedTeamStanding.objects.filter(league=league).order_by("predicted_position")[:8]
    top8 = [p.team for p in top8_qs]

    playoffs = list(KnockoutPlayoff.objects.filter(tournament=tournament).order_by("id"))
    winners = [p.winner for p in playoffs]
    if len(winners) < 8:
        raise RuntimeError(f"Only {len(winners)} playoff winners available - cannot build R16.")

    r16 = KnockoutRound.objects.get(tournament=tournament, name="Round of 16")
    # remove existing ties to be idempotent
    KnockoutTie.objects.filter(round=r16).delete()

    for i in range(8):
        KnockoutTie.objects.create(round=r16, team1=top8[i], team2=winners[i], status="PENDING")

    return r16, "Round of 16 created"


def _simulate_knockout_round(round_obj, season=None, deterministic_seed=None):
    """
    Simulate all ties in a given round:
    - For non-Final rounds: two-leg simulation (home+away)
    - For Final: single-leg neutral (ET + pens)
    Saves all goal fields, agg fields, decided_by, result_text and winner.
    Returns list of winners in tie order.
    """
    if deterministic_seed is not None:
        random.seed(deterministic_seed); np.random.seed(deterministic_seed)
    elif DEFAULT_SEED is not None:
        random.seed(DEFAULT_SEED); np.random.seed(DEFAULT_SEED)

    ties = list(KnockoutTie.objects.filter(round=round_obj).order_by("id"))
    winners = []
    league = round_obj.tournament.league

    is_final = (round_obj.name.strip().lower() == "final")

    for tie in ties:
        # skip already simulated ties
        if tie.status == "FINISHED":
            if tie.winner:
                winners.append(tie.winner)
            continue

        t1 = tie.team1
        t2 = tie.team2
        # safety - if a tie lacks a team skip
        if not t1 or not t2:
            continue

        s1 = _team_stats_for_sim(t1, season, league)
        s2 = _team_stats_for_sim(t2, season, league)

        if is_final:
            # single-leg at neutral stadium: simulate without home advantage
            h, a = _simulate_single_leg(s1, s2, home=False)
            decided_by = "win"
            winner = t1 if h > a else (t2 if a > h else None)

            if winner is None:
                # extra time
                et_h, et_a = _simulate_single_leg(s1, s2, home=False)
                h_et = h + et_h
                a_et = a + et_a
                if h_et != a_et:
                    winner = t1 if h_et > a_et else t2
                    decided_by = "extra_time"
                    h, a = h_et, a_et
                else:
                    # penalties
                    pen_w = _simulate_penalties(t1.id, t2.id, s1["elo"], s2["elo"])
                    winner = t1 if pen_w == 1 else t2
                    decided_by = "penalties"
                    # we don't store individual penscores for final here (could be extended)

            # persist final results in leg1 fields (we use leg1 as single-leg fields)
            tie.leg1_home_goals = h
            tie.leg1_away_goals = a
            tie.leg2_home_goals = None
            tie.leg2_away_goals = None
            tie.agg_team1 = h
            tie.agg_team2 = a
            tie.winner = winner
            tie.decided_by = decided_by
            tie.status = "FINISHED"
            tie.result_text = f"{t1.name} {h}-{a} {t2.name} → Winner: {winner.name} ({decided_by})"
            tie.save()
            winners.append(winner)
            continue

        # Non-final: two-leg simulation
        l1h, l1a = _simulate_single_leg(s1, s2, home=True)   # t1 home
        l2h, l2a = _simulate_single_leg(s2, s1, home=True)   # t2 home

        # use dict-based helper
        res = _decide_two_leg_winner((l1h, l1a), (l2h, l2a))
        winner = t1 if res["winner"] == "team1" else t2
        decided_by = res["decided_by"]
        agg1, agg2 = res["agg"]
        et1, et2 = res["et"]
        pens = res["pens"]

        # store values
        tie.leg1_home_goals = l1h
        tie.leg1_away_goals = l1a
        tie.leg2_home_goals = l2h
        tie.leg2_away_goals = l2a
        tie.agg_team1 = agg1
        tie.agg_team2 = agg2
        tie.winner = winner
        tie.decided_by = decided_by
        tie.status = "FINISHED"

        # compose result_text with ET/pens when applicable
        if decided_by == "extra_time":
            tie.result_text = (
                f"Leg1: {t1.name} {l1h}-{l1a} {t2.name} | "
                f"Leg2: {t2.name} {l2h}-{l2a} {t1.name} | "
                f"ET: {et1}-{et2} | Agg: {agg1}-{agg2} → Winner: {winner.name} (extra_time)"
            )
        elif decided_by == "penalties":
            pens1, pens2 = pens
            tie.result_text = (
                f"Leg1: {t1.name} {l1h}-{l1a} {t2.name} | "
                f"Leg2: {t2.name} {l2h}-{l2a} {t1.name} | "
                f"Agg: {agg1}-{agg2} | Pens: {pens1}-{pens2} → Winner: {winner.name} (penalties)"
            )
        else:
            tie.result_text = (
                f"Leg1: {t1.name} {l1h}-{l1a} {t2.name} | "
                f"Leg2: {t2.name} {l2h}-{l2a} {t1.name} | "
                f"Agg: {agg1}-{agg2} → Winner: {winner.name} (agg)"
            )

        tie.save()
        winners.append(winner)

    return winners


@transaction.atomic
def run_full_knockout(tournament_id, season, deterministic_seed=None):
    """
    Simulate R16 -> QF -> SF -> Final.
    Behavior:
      - For each round in order: simulate all existing ties (those with status != FINISHED).
      - Collect winners, create next-round ties (team order = winner order).
      - Next round simulation runs in the next loop iteration.
    Returns champion Team or None.
    """
    if deterministic_seed is not None:
        random.seed(deterministic_seed); np.random.seed(deterministic_seed)
    elif DEFAULT_SEED is not None:
        random.seed(DEFAULT_SEED); np.random.seed(DEFAULT_SEED)

    tournament = KnockoutTournament.objects.get(id=tournament_id)
    rounds = list(KnockoutRound.objects.filter(tournament=tournament).order_by("order"))

    for r_idx, r in enumerate(rounds):
        # simulate current round ties (if any)
        winners = _simulate_knockout_round(r, season=season, deterministic_seed=deterministic_seed)

        # build next round ties (unscored PENDING ties) from winners
        if r_idx + 1 < len(rounds) and winners:
            next_round = rounds[r_idx + 1]
            # clear any existing ties for next round (we will create fresh)
            KnockoutTie.objects.filter(round=next_round).delete()
            # pair winners sequentially
            for i in range(0, len(winners), 2):
                t1 = winners[i]
                t2 = winners[i + 1] if (i + 1) < len(winners) else None
                if t2 is None:
                    # bye edge-case: create finished bye tie
                    KnockoutTie.objects.create(
                        round=next_round, team1=t1, team2=t1,
                        winner=t1, decided_by="bye", status="FINISHED",
                        result_text=f"Bye: {t1.name}", agg_team1=0, agg_team2=0
                    )
                else:
                    # create pending tie — will be simulated on next loop iteration
                    KnockoutTie.objects.create(round=next_round, team1=t1, team2=t2, status="PENDING")

    # after final, find champion
    final_round = rounds[-1]
    final_tie = KnockoutTie.objects.filter(round=final_round).first()
    if final_tie and final_tie.winner:
        return final_tie.winner
    # fallback: pick any team in final
    return final_tie.team1 if final_tie else None


# ---------- top-level pipeline ----------
@transaction.atomic
def run_ucl_pipeline(season, league_id, tournament_name="UEFA Champions League", deterministic_seed=None):
    """
    Full idempotent pipeline:
      - deletes existing tournament for season+league
      - generate_ucl_format()
      - simulate_playoffs()
      - build_round_of_16_from_playoffs()
      - run_full_knockout()
    Returns dict with status and champion.
    """
    if deterministic_seed is not None:
        random.seed(deterministic_seed); np.random.seed(deterministic_seed)
    elif DEFAULT_SEED is not None:
        random.seed(DEFAULT_SEED); np.random.seed(DEFAULT_SEED)

    # remove existing tournament (idempotence)
    KnockoutTournament.objects.filter(season=season, league_id=league_id).delete()

    # create structure (playoffs + rounds)
    tournament, msg = generate_ucl_format(season=season, league_id=league_id, tournament_name=tournament_name)
    if tournament is None:
        return {"ok": False, "message": msg, "tournament_id": None, "champion": None}

    # simulate playoffs (9-24)
    simulate_playoffs(tournament.id, season, deterministic_seed=deterministic_seed)

    # build R16 ties
    try:
        r16, r16_msg = build_round_of_16_from_playoffs(tournament.id, season)
    except Exception as e:
        return {"ok": False, "message": f"Failed to build R16: {e}", "tournament_id": tournament.id, "champion": None}

    # run knockout rounds (R16 -> QF -> SF -> Final)
    champion = run_full_knockout(tournament.id, season, deterministic_seed=deterministic_seed)

    return {"ok": True, "message": "UCL pipeline completed", "tournament_id": tournament.id,
            "champion": champion.name if champion else None, "champion_team": champion}
