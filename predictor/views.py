from django.shortcuts import render
from . import models
from django.shortcuts import render, get_object_or_404
# Create your views here.

def home_page(request):
    leagues = [
        {"id": 39, "name": "Premier League", "logo": "premierleague.png"},
        {"id": 140, "name": "La Liga", "logo": "laliga.png"},
        {"id": 78, "name": "Bundesliga", "logo": "bundesliga.png"},
        {"id": 135, "name": "Serie A", "logo": "seriea.png"},
        {"id": 61, "name": "Ligue 1", "logo": "ligue1.png"},
        {"id": 2, "name": "Champions League", "logo": "ucl.png"},
        {"id": 3, "name": "Europa League", "logo": "uel.png"},
    ]
    slides = models.Slider.objects.all()
    context = {
        'leagues': leagues,
        'slides': slides,
    }
    return render(request, 'predictor/index.html', context=context)


def league_detail(request, league_id, view_type="standing"):
    league = get_object_or_404(models.League, api_id=league_id)

    if view_type == "predicted":
        standings = models.PredictedTeamStanding.objects.filter(league=league).order_by('predicted_position')
    else:
        standings = models.TeamStanding.objects.filter(league=league).order_by('position')

    return render(request, 'predictor/league.html', {
        'league': league,
        'standings': standings,
        'view_type': view_type,
    })


def knockout_tournaments(request):
    # Only UCL (id = 2) and UEL (id = 3)
    allowed_ids = [2, 3]

    tournaments = models.KnockoutTournament.objects.filter(
        league__api_id__in=allowed_ids
    ).order_by('-season')

    return render(request, 'predictor/tournaments.html', {
        'tournaments': tournaments
    })

def league_knockout(request, league_id):
    league = get_object_or_404(models.League, api_id=league_id)


    # Only UCL (2) and UEL (3)
    if league.api_id not in [2, 3]:
        return render(request, "predictor/knockout_not_allowed.html")

    tournaments = models.KnockoutTournament.objects.filter(
        league=league
    ).order_by('-season')

    return render(request, 'predictor/tournaments.html', {
        "league": league,
        "tournaments": tournaments
    })


def knockout_tournament_detail(request, tournament_id):
    tournament = get_object_or_404(models.KnockoutTournament, id=tournament_id)

    # Reject access if tournament is NOT UCL / UEL
    if tournament.league.api_id not in [2, 3]:
        return render(request, "predictor/knockout_not_allowed.html")


    rounds = models.KnockoutRound.objects.filter(tournament=tournament).order_by('order')

    bracket = []
    for rnd in rounds:
        ties = models.KnockoutTie.objects.filter(round=rnd)
        bracket.append({
            "round": rnd,
            "ties": ties
        })

    # final winner
    final_round = rounds.last()
    final_tie = models.KnockoutTie.objects.filter(round=final_round).first()
    winner = final_tie.winner if final_tie else None

    return render(request, 'predictor/components/tournament_detail.html', {
        'tournament': tournament,
        'bracket': bracket,
        'winner': winner
    })


