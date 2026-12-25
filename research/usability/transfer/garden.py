def seed_trays(herbs: int) -> int:
    """Count 12-cell trays for herb seedlings."""
    return (herbs + 11) // 12
