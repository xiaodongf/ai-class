import json
from pathlib import Path


def load_expenses(path: str) -> list[dict]:
    p = Path(path)
    if not p.exists():
        return []
    return json.loads(p.read_text(encoding="utf-8"))


def save_expenses(path: str, expenses: list[dict]) -> None:
    Path(path).write_text(json.dumps(expenses, indent=2), encoding="utf-8")


def add_expense(expenses: list[dict], item: str, category: str, amount: float) -> dict:
    if amount < 0:
        raise ValueError("Expense amount cannot be negative")
    entry = {"item": item, "category": category, "amount": round(float(amount), 2)}
    expenses.append(entry)
    return entry


def total_spent(expenses: list[dict]) -> float:
    return round(sum(e["amount"] for e in expenses), 2)


def summarize_by_category(expenses: list[dict]) -> dict[str, float]:
    totals: dict[str, float] = {}
    for e in expenses:
        cat = e["category"]
        totals[cat] = round(totals.get(cat, 0.0) + e["amount"], 2)
    return totals
