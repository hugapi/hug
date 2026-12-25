def seed_trays(herbs: int, flowers: int = 0) -> int:
    """Count shared 12-cell trays for herb and flower seedlings."""
    return (herbs + flowers + 11) // 12
