from collections.abc import Iterable


def excluded_contact_ids(employee_ids: Iterable[int], group_ids: Iterable[int]) -> list[int]:
    return sorted(set(employee_ids).union(group_ids))
