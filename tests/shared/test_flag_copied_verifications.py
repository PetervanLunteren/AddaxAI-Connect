"""The rule in scripts/flag_copied_verifications.py, without a database."""
import importlib.util
import os
from datetime import datetime, timedelta

_PATH = os.path.join(os.path.dirname(__file__), "..", "..", "scripts", "flag_copied_verifications.py")
_spec = importlib.util.spec_from_file_location("flag_copied_verifications", _PATH)
flag_copied_verifications = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(flag_copied_verifications)
Save = flag_copied_verifications.Save
find_suspects = flag_copied_verifications.find_suspects

T0 = datetime(2026, 11, 16, 10, 11, 23)


def row(species, count=1, sex="unknown", life_stage="unknown", behavior="unknown"):
    return (species, count, sex, life_stage, behavior)


def save(image_id, seconds, rows=(), ai=(), user=4):
    return Save(
        image_id=image_id,
        user_id=user,
        verified_at=T0 + timedelta(seconds=seconds),
        rows=tuple(sorted(rows)),
        ai_labels=frozenset(ai),
    )


def test_roe_deer_copied_onto_a_vehicle():
    # spw 2f6a9cdf: seven roe deer in a row, then a vehicle photo 3.6 s later.
    saves = [save(1, 0, [row("roe_deer")], ["roe_deer"]),
             save(2, 3.6, [row("roe_deer")], ["vehicle"])]
    assert find_suspects(saves) == [2]


def test_person_copied_onto_a_red_deer():
    # spw c7aed88a
    saves = [save(1, 0, [row("person")], ["person"]),
             save(2, 1.6, [row("person")], ["red_deer"])]
    assert find_suspects(saves) == [2]


def test_fox_copied_onto_a_red_deer():
    # spw d44772d5
    saves = [save(1, 0, [row("fox")], ["fox"]),
             save(2, 2.4, [row("fox")], ["red_deer"])]
    assert find_suspects(saves) == [2]


def test_empty_copied_onto_a_photo_with_an_animal():
    saves = [save(1, 0, [], []),
             save(2, 0.9, [], ["wild_boar"])]
    assert find_suspects(saves) == [2]


def test_a_burst_of_the_same_species_is_not_suspect():
    saves = [save(1, 0, [row("fox")], ["fox"]),
             save(2, 0.8, [row("fox")], ["fox"]),
             save(3, 1.6, [row("fox")], ["fox"])]
    assert find_suspects(saves) == []


def test_empty_after_empty_with_nothing_shown_is_not_suspect():
    assert find_suspects([save(1, 0, [], []), save(2, 0.5, [], [])]) == []


def test_other_rows_than_the_save_before_are_not_suspect():
    saves = [save(1, 0, [row("fox")], ["fox"]),
             save(2, 1, [row("badger")], ["red_deer"])]
    assert find_suspects(saves) == []


def test_rows_compare_as_a_whole():
    # Same species, but the count or the sex was set for this photo.
    saves = [save(1, 0, [row("red_deer")], ["red_deer"]),
             save(2, 1, [row("red_deer", count=2)], ["fox"]),
             save(3, 2, [row("red_deer", count=2, sex="female")], ["fox"])]
    assert find_suspects(saves) == []


def test_exactly_the_limit_is_suspect_and_just_over_is_not():
    limit = flag_copied_verifications.MAX_GAP_SECONDS
    on_the_limit = [save(1, 0, [row("fox")], ["fox"]), save(2, limit, [row("fox")], ["badger"])]
    over_the_limit = [save(1, 0, [row("fox")], ["fox"]), save(2, limit + 0.1, [row("fox")], ["badger"])]
    assert find_suspects(on_the_limit) == [2]
    assert find_suspects(over_the_limit) == []


def test_the_save_before_must_be_by_the_same_person():
    saves = [save(1, 0, [row("fox")], ["fox"], user=4),
             save(2, 1, [row("fox")], ["badger"], user=7)]
    assert find_suspects(saves) == []


def test_each_person_is_compared_with_their_own_save_before():
    # Two people verifying at the same time do not interleave.
    saves = [save(1, 0, [row("fox")], ["fox"], user=4),
             save(2, 0.5, [row("badger")], ["badger"], user=7),
             save(3, 1, [row("fox")], ["red_deer"], user=4)]
    assert find_suspects(saves) == [3]


def test_a_first_save_is_never_suspect():
    assert find_suspects([save(1, 0, [row("fox")], ["badger"])]) == []


def test_a_chain_of_copies_is_found_whole():
    saves = [save(1, 0, [row("roe_deer")], ["roe_deer"]),
             save(2, 1, [row("roe_deer")], ["vehicle"]),
             save(3, 2, [row("roe_deer")], ["person"])]
    assert find_suspects(saves) == [2, 3]


def test_one_species_shown_by_the_ai_is_enough():
    # The AI showed a dog next to the person, so the rows fit this photo.
    saves = [save(1, 0, [row("dog"), row("person")], ["dog", "person"]),
             save(2, 1, [row("dog"), row("person")], ["person"])]
    assert find_suspects(saves) == []


def test_order_of_the_input_does_not_matter():
    saves = [save(2, 1, [row("fox")], ["badger"]), save(1, 0, [row("fox")], ["fox"])]
    assert find_suspects(saves) == [2]
