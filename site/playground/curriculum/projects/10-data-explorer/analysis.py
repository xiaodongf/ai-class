import pandas as pd
import matplotlib.pyplot as plt


def load_stats(csv_path: str) -> pd.DataFrame:
    df = pd.read_csv(csv_path)
    return df.sort_values("Points", ascending=False).reset_index(drop=True)


def team_averages(df: pd.DataFrame) -> pd.DataFrame:
    return df.groupby("Team")[["Points", "Assists"]].mean().round(2)


def plot_top_scorers(df: pd.DataFrame, top_n: int = 5) -> None:
    top = df.head(top_n).iloc[::-1]
    fig, ax = plt.subplots(figsize=(6.5, 3.4))
    ax.barh(top["Player"], top["Points"], color="#4f46e5")
    ax.set_title(f"Top {top_n} Scorers (Points Per Game)")
    ax.set_xlabel("Points")
    plt.tight_layout()
    plt.show()
