"""The evaluation reads a direction from each brief's trust bullet. These pin down how."""
from loadline.evaluate import trust_call


def test_reads_the_direction_of_a_forward_looking_call():
    assert trust_call("- **How much to trust it:** Moderately, but it may be too low. Similar days...") == "higher"
    assert trust_call("- **How much to trust it:** This forecast looks too high. Six similar past days...") == "lower"
    assert trust_call("- **Trust:** The risk is that demand comes in higher than forecast.") == "higher"
    assert trust_call("- **Fairly high trust, maybe slightly low.** Over the past month...") == "higher"


def test_ignores_remarks_about_past_misses():
    text = ("- **How much to trust it:** Fairly well, but demand could come in higher. "
            "Over the last 30 days the forecast peak ran 0.7 GW too high on average.")
    assert trust_call(text) == "higher"
    assert trust_call("- **How much to trust it:** Last month it ran 0.7 GW too high. Fairly well.") is None


def test_no_call_without_a_trust_bullet():
    assert trust_call("- **What drives the day:** Heat. It may be too high.") is None
    assert trust_call(None) is None
