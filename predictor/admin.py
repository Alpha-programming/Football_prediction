from django.contrib import admin
from . import models


@admin.register(models.Slider)
class SliderAdmin(admin.ModelAdmin):
    list_display = ['pk', 'title', 'description', 'image']
    list_display_links = ['pk', 'title']


# ====================== INLINE ======================

class TeamStandingInline(admin.TabularInline):
    model = models.TeamStanding
    extra = 0
    ordering = ("position", )
    fields = ("position", "name", "matches", "goals_scored", "goals_conceded", "points", 'season')


# ====================== LEAGUE ======================

@admin.register(models.League)
class LeagueAdmin(admin.ModelAdmin):
    list_display = ("name", "api_id", "logo")
    search_fields = ("name",)
    inlines = [TeamStandingInline]
    ordering = ("name",)


# ====================== TEAM STANDING ======================

@admin.register(models.TeamStanding)
class TeamStandingAdmin(admin.ModelAdmin):
    list_display = (
        "league", "team", "position", "name", "matches",
        "goals_scored", "goals_conceded", "points", "updated_at",'season'
    )
    list_filter = ("league", "updated_at")
    search_fields = ("name", "team__name")
    ordering = ("league", "position")
    list_editable = ("position", "points", "matches")


# ====================== PREDICTED STANDING ======================

@admin.register(models.PredictedTeamStanding)
class PredictedTeamStandingAdmin(admin.ModelAdmin):
    list_display = (
        "league",
        "team_name_display",
        "predicted_position",
        "predicted_points",
        "predicted_goals_scored",
        "predicted_goals_conceded",
        "model_used",
        "confidence",
        "generated_at",
    )

    list_filter = ("league", "model_used", "generated_at")
    search_fields = ("team__name",)
    ordering = ("league", "predicted_position")

    @admin.display(description="Team Name")
    def team_name_display(self, obj):
        return obj.team.name


# ====================== TEAM ======================

@admin.register(models.Team)
class TeamAdmin(admin.ModelAdmin):
    list_display = ("name", "api_id", "get_leagues")
    search_fields = ("name", "api_id")
    list_filter = ("season_stats__league__name",)

    def get_leagues(self, obj):
        leagues = obj.season_stats.values_list("league__name", flat=True).distinct()
        return ", ".join(leagues)
    get_leagues.short_description = "Leagues"


# ====================== TEAM STATS ======================

@admin.register(models.TeamSeasonStats)
class TeamSeasonStatsAdmin(admin.ModelAdmin):
    list_display = (
        "team", "league", "season", "matches_played",
        "wins", "draws", "losses",
        "goals_scored", "goals_conceded", "goal_difference",
        "points", "ppg", "xg", "xga", "elo",
        "recent_form", "form_score",
        "shots_per_game", "shots_on_target_per_game",
        "possession_avg", "clean_sheets", "failed_to_score",
        "yellow_cards", "red_cards",
        "updated_at",
    )

    list_filter = ("season", "league")
    search_fields = ("team__name",)
    ordering = ("season", "-elo")
    list_editable = ("wins", "draws", "losses", "points", "ppg")


# ====================== MATCH ======================

@admin.register(models.Match)
class MatchAdmin(admin.ModelAdmin):
    list_display = (
        "league", "season", "home_team", "away_team", "date", "status",
        "home_goals", "away_goals", "home_xg", "away_xg",
        "home_odds", "draw_odds", "away_odds",
        "home_shots", "away_shots",
        "home_shots_on_target", "away_shots_on_target",
        "attendance", "expected_result",
    )

    list_filter = ("league", "season", "status")
    search_fields = ("home_team__name", "away_team__name")
    ordering = ("-date",)


# ====================== MATCH PREDICTION ======================

@admin.register(models.MatchPrediction)
class MatchPredictionAdmin(admin.ModelAdmin):
    list_display = (
        "match",
        "predicted_home_goals",
        "predicted_away_goals",
        "win_probability_home",
        "win_probability_draw",
        "win_probability_away",
        "model_used",
        "created_at",
    )

    list_filter = ("model_used", "created_at")
    ordering = ("-created_at",)

# ---------------------------
# KnockoutTie Inline
# ---------------------------

class KnockoutTieInline(admin.TabularInline):
    model = models.KnockoutTie
    extra = 0

    fields = (
        "team1", "team2",
        "leg1_home_goals", "leg1_away_goals",
        "leg2_home_goals", "leg2_away_goals",
        "agg_team1", "agg_team2",
        "winner", "decided_by", "status"
    )

    readonly_fields = (
        "leg1_home_goals", "leg1_away_goals",
        "leg2_home_goals", "leg2_away_goals",
        "agg_team1", "agg_team2",
        "winner", "decided_by", "status"
    )

    ordering = ("id",)


# ---------------------------
# KnockoutTournament Admin
# ---------------------------

@admin.register(models.KnockoutTournament)
class KnockoutTournamentAdmin(admin.ModelAdmin):
    list_display = ("name", "season", "league", "created_at")
    list_filter = ("season", "league")
    search_fields = ("name",)
    ordering = ("-season", "-created_at")


# ---------------------------
# KnockoutRound Admin
# ---------------------------

@admin.register(models.KnockoutRound)
class KnockoutRoundAdmin(admin.ModelAdmin):
    list_display = ("tournament", "name", "order")
    list_filter = ("tournament",)
    ordering = ("tournament", "order")

    inlines = [KnockoutTieInline]


# ---------------------------
# KnockoutTie Admin
# ---------------------------

@admin.register(models.KnockoutTie)
class KnockoutTieAdmin(admin.ModelAdmin):
    list_display = (
        "round",
        "team1", "team2",
        "agg_team1", "agg_team2",
        "winner",
        "decided_by",
        "status"
    )

    list_filter = (
        "round__tournament",
        "round__name",
        "status",
    )

    readonly_fields = (
        "winner",
        "decided_by",
        "agg_team1",
        "agg_team2",
        "leg1_home_goals", "leg1_away_goals",
        "leg2_home_goals", "leg2_away_goals",
        "status",
    )

    search_fields = ("team1__name", "team2__name")
    ordering = ("round", "id")
