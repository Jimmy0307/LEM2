"""Stable union: retain first occurrence, never reorder or prune rules."""
def union_rules(client_rules):
    """Deduplicate equal condition sets AND class in client arrival order."""
    seen, output = set(), []
    for rules in client_rules:
        for rule in rules:
            if rule.key() not in seen:
                seen.add(rule.key())
                output.append(rule)
    return output
