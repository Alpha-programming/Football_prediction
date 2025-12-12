from django.db import models
from django.contrib.auth.models import User
from django.urls import reverse

# Create your models here.

class Slider(models.Model):
    title = models.CharField(max_length=40, )
    description = models.TextField()
    image = models.ImageField(upload_to='slides/')

    def __str__(self):
        return self.title

    class Meta:
        verbose_name = 'slides'
        verbose_name_plural = 'slides'

class League(models.Model):
    name = models.CharField(max_length=100)
    api_id = models.IntegerField()
    logo = models.CharField(max_length=100, null=True)

    def __str__(self):
        return self.name

class Team(models.Model):
    name = models.CharField(max_length=200)
    api_id = models.IntegerField()      # original API id
    league = models.ForeignKey(League, on_delete=models.CASCADE, related_name="teams", null=True)
    logo = models.URLField(null=True, blank=True)

    class Meta:
        unique_together = ('api_id', 'league')  # allow same team in different leagues



class TeamStanding(models.Model):
    league = models.ForeignKey(League, on_delete=models.CASCADE, related_name='standings')
    team = models.ForeignKey(Team, on_delete=models.CASCADE, related_name='standings', null=True)
    position = models.IntegerField()
    name = models.CharField(max_length=100)
    goals_scored = models.IntegerField()
    goals_conceded = models.IntegerField()
    points = models.IntegerField()
    updated_at = models.DateField(auto_now=True)
    matches = models.IntegerField(null=True)
    season = models.IntegerField(default=2025)

    def __str__(self):
        return f"{self.position}. {self.name}"

    class Meta:
        unique_together = ('league', 'team')



class PredictedTeamStanding(models.Model):
    league = models.ForeignKey(League, on_delete=models.CASCADE)
    team = models.ForeignKey(Team, on_delete=models.CASCADE, null=True)
    season = models.IntegerField(default=2025)

    predicted_position = models.IntegerField()
    predicted_points = models.IntegerField(null=True, blank=True)
    predicted_goals_scored = models.IntegerField(null=True, blank=True)
    predicted_goals_conceded = models.IntegerField(null=True, blank=True)

    model_used = models.CharField(max_length=50, default="elo-xg")
    confidence = models.FloatField(null=True, blank=True)

    generated_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"{self.predicted_position}. {self.team.name} (Predicted)"




class TeamSeasonStats(models.Model):
    team = models.ForeignKey(Team, on_delete=models.CASCADE, related_name="season_stats")
    season = models.IntegerField()
    league = models.ForeignKey(League, on_delete=models.CASCADE, related_name="teams_in_league",default=1)

    # Basic stats
    matches_played = models.IntegerField(default=0)
    goals_scored = models.IntegerField(default=0)
    goals_conceded = models.IntegerField(default=0)
    points = models.IntegerField(default=0)

    # Advanced metrics (important for prediction)
    xg = models.FloatField(default=0)
    xga = models.FloatField(default=0)
    elo = models.FloatField(default=1500)  # starting ELO

    # 🔥 NEW FIELDS FOR ML 🔥
    recent_form = models.CharField(max_length=10, null=True, blank=True)  # Example: "WWDLW"
    goal_difference = models.IntegerField(default=0)  # goals_scored - goals_conceded

    # Optional but very useful
    shots_per_game = models.FloatField(null=True, blank=True)
    shots_on_target_per_game = models.FloatField(null=True, blank=True)
    possession_avg = models.FloatField(null=True, blank=True)

    wins = models.IntegerField(default=0, null=True)
    draws = models.IntegerField(default=0, null=True)
    losses = models.IntegerField(default=0, null=True)

    clean_sheets = models.IntegerField(default=0, null=True)
    failed_to_score = models.IntegerField(default=0, null=True)

    yellow_cards = models.IntegerField(null=True, blank=True)
    red_cards = models.IntegerField(null=True, blank=True)

    ppg = models.FloatField(default=0, null=True)
    form_score = models.FloatField(default=0, null=True)

    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f"{self.team.name} ({self.season})"

    class Meta:
        unique_together = ('team', 'season', 'league')

class Match(models.Model):
    league = models.ForeignKey(League, on_delete=models.CASCADE)
    season = models.IntegerField()

    home_team = models.ForeignKey(Team, on_delete=models.CASCADE, related_name="home_matches")
    away_team = models.ForeignKey(Team, on_delete=models.CASCADE, related_name="away_matches")

    date = models.DateField()

    # Results
    home_goals = models.IntegerField(null=True, blank=True)
    away_goals = models.IntegerField(null=True, blank=True)

    # Expected goals
    home_xg = models.FloatField(null=True, blank=True)
    away_xg = models.FloatField(null=True, blank=True)

    status = models.CharField(max_length=20)  # "Scheduled", "Finished", etc.

    # Extra ML data
    home_odds = models.FloatField(null=True, blank=True)
    draw_odds = models.FloatField(null=True, blank=True)
    away_odds = models.FloatField(null=True, blank=True)

    home_shots = models.IntegerField(null=True, blank=True)
    away_shots = models.IntegerField(null=True, blank=True)
    home_shots_on_target = models.IntegerField(null=True, blank=True)
    away_shots_on_target = models.IntegerField(null=True, blank=True)

    home_yellow_cards= models.IntegerField(null=True, blank=True)
    away_yellow_cards = models.IntegerField(null=True, blank=True)

    home_red_cards = models.IntegerField(null=True, blank=True)
    away_red_cards = models.IntegerField(null=True, blank=True)

    home_possession = models.IntegerField(null=True, blank=True)
    away_possession = models.IntegerField(null=True, blank=True)

    home_total_passes = models.IntegerField(null=True, blank=True)
    away_total_passes = models.IntegerField(null=True, blank=True)

    home_accurate_passes = models.IntegerField(null=True, blank=True)
    away_accurate_passes = models.IntegerField(null=True, blank=True)

    attendance = models.IntegerField(null=True, blank=True)
    expected_result = models.CharField(max_length=10, null=True, blank=True)

    def __str__(self):
        return f"{self.home_team} vs {self.away_team} - {self.date}"

    class Meta:
        unique_together = ('home_team', 'away_team', 'date')

class MatchPrediction(models.Model):
    match = models.ForeignKey(Match, on_delete=models.CASCADE)

    predicted_home_goals = models.FloatField(null=True)
    predicted_away_goals = models.FloatField(null=True)

    win_probability_home = models.FloatField(null=True)
    win_probability_draw = models.FloatField(null=True)
    win_probability_away = models.FloatField(null=True)

    model_used = models.CharField(max_length=50)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"{self.match} ({self.predicted_home_goals}-{self.predicted_away_goals})"


# -----------------------------
# Knockout Tournament Model
# (UCL / UEL / World Cup type)
# -----------------------------
class KnockoutTournament(models.Model):
    name = models.CharField(max_length=120)  # Champions League 2025
    season = models.IntegerField()
    league = models.ForeignKey(League, on_delete=models.CASCADE)

    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"{self.name} {self.season}"


class KnockoutRound(models.Model):
    """Round of 16, Quarter Final, Semi Final, Final"""
    tournament = models.ForeignKey(KnockoutTournament, on_delete=models.CASCADE)
    name = models.CharField(max_length=50)  # R16/QF/SF/Final
    order = models.IntegerField()  # 1=R16 2=QF 3=SF 4=Final ...

    class Meta:
        ordering = ['order']

    def __str__(self):
        return f"{self.tournament.name} - {self.name}"


class KnockoutTie(models.Model):
    round = models.ForeignKey(KnockoutRound, on_delete=models.CASCADE)

    team1 = models.ForeignKey(Team, on_delete=models.CASCADE, related_name="tie_home")
    team2 = models.ForeignKey(Team, on_delete=models.CASCADE, related_name="tie_away",
                              null=True, blank=True)  # <-- FIX HERE

    winner = models.ForeignKey(Team, on_delete=models.SET_NULL, null=True, blank=True, related_name="tie_winner")
    decided_by = models.CharField(max_length=30, blank=True, null=True)

    leg1_home_goals = models.IntegerField(null=True, blank=True)
    leg1_away_goals = models.IntegerField(null=True, blank=True)
    leg2_home_goals = models.IntegerField(null=True, blank=True)
    leg2_away_goals = models.IntegerField(null=True, blank=True)

    agg_team1 = models.IntegerField(null=True, blank=True)
    agg_team2 = models.IntegerField(null=True, blank=True)

    status = models.CharField(max_length=20, default="PENDING")
    result_text = models.CharField(max_length=255, null=True, blank=True)

    def __str__(self):
        return f"{self.team1} vs {self.team2 or 'Playoff Winner'}"


# Special for UCL new format
class KnockoutPlayoff(models.Model):
    """9–24 ranking playoff ties before Round of 16"""
    tournament = models.ForeignKey(KnockoutTournament, on_delete=models.CASCADE)
    team1 = models.ForeignKey(Team, on_delete=models.CASCADE, related_name="ucl_playoff_team1")
    team2 = models.ForeignKey(Team, on_delete=models.CASCADE, related_name="ucl_playoff_team2")

    winner = models.ForeignKey(Team, on_delete=models.SET_NULL, null=True, blank=True)

    leg1_home_goals = models.IntegerField(null=True, blank=True)
    leg1_away_goals = models.IntegerField(null=True, blank=True)
    leg2_home_goals = models.IntegerField(null=True, blank=True)
    leg2_away_goals = models.IntegerField(null=True, blank=True)

    agg_team1 = models.IntegerField(null=True, blank=True)
    agg_team2 = models.IntegerField(null=True, blank=True)

    decided_by = models.CharField(max_length=30, null=True, blank=True) # agg/et/pen

    status = models.CharField(max_length=20, default="PENDING")
    result_text = models.CharField(max_length=255, null=True, blank=True)

    def __str__(self):
        return f"Playoff: {self.team1.name} vs {self.team2.name}"
