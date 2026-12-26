from tracker import add_expense, summarize_by_category, total_spent


def test_add_and_total():
    items = []
    add_expense(items, "Apple", "Snacks", 1.5)
    add_expense(items, "Book", "School", 12.0)
    assert total_spent(items) == 13.5


def test_summarize_by_category():
    items = [
        {"item": "A", "category": "Food", "amount": 5.0},
        {"item": "B", "category": "Food", "amount": 3.25},
        {"item": "C", "category": "Games", "amount": 10.0},
    ]
    summary = summarize_by_category(items)
    assert summary == {"Food": 8.25, "Games": 10.0}


def test_reject_negative_amount():
    try:
        add_expense([], "Refund?", "Other", -2.0)
        assert False, "Expected ValueError for negative amount"
    except ValueError:
        assert True
