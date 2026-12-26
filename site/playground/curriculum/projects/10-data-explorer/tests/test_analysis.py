from analysis import load_stats, team_averages


def test_load_stats_sorted():
    df = load_stats("data/stats.csv")
    assert len(df) == 6
    assert df.iloc[0]["Player"] == "Maya Chen"


def test_team_averages():
    df = load_stats("data/stats.csv")
    avgs = team_averages(df)
    assert set(avgs.index) == {"Falcons", "Comets", "Titans"}
    assert avgs.loc["Falcons", "Points"] > 24.0
