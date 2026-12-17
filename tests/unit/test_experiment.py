import pytest

from commerce_lab.evaluation.experiment import (
    allocation_check,
    assign,
    conversion_difference,
    planned_sample_size,
)


def test_stable_user_level_assignment_and_srm() -> None:
    assert assign(" ", "study", "salt") is None
    assignments = {user: assign(f"u_{user}", "study", "salt") for user in range(1000)}
    assert set(assignments.values()) == {"control", "treatment"}
    assert assignments == {
        user: assign(f"u_{user}", "study", "salt") for user in reversed(range(1000))
    }
    assert (
        sum(
            value != assign(f"u_{user}", "different", "salt")
            for user, value in assignments.items()
        )
        > 0
    )
    assert allocation_check(500, 500)["p_value"] == 1
    assert allocation_check(600, 400)["flagged"] is True
    assert allocation_check(2, 1)["p_value"] is None


def test_power_planning_and_wilson_interval_at_the_boundaries() -> None:
    assert planned_sample_size(0.08, 0.02, 0.05, 0.8) == 3213
    same = conversion_difference(0, 100, 0, 100)
    assert same["relative_lift"] is None and same["difference"] == 0
    assert same["ci95"] == pytest.approx([-0.0369935, 0.0369935])
    delta = conversion_difference(10, 100, 20, 100)
    assert delta["difference"] == pytest.approx(0.1)
    assert delta["relative_lift"] == pytest.approx(1)
    assert conversion_difference(0, 0, 1, 12)["ci95"] is None
