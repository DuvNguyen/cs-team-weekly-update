import openings


def test_first_sentence():
    assert openings.first_sentence("It is a pleasure. More.") == "It is a pleasure."
    assert openings.first_sentence("  Hope   all is well!  Then ") == "Hope all is well!"
    assert openings.first_sentence("No full stop here") == "No full stop here"
    assert openings.first_sentence("") == ""


def test_same_first_three_words_is_too_close():
    assert openings.too_close("It is a pleasure to share our update.", ["It is a pleasure to connect again."])


def test_different_start_and_little_overlap_is_fine():
    assert not openings.too_close("Great news on traffic this period.", ["It is a pleasure to connect again."])


def test_high_word_overlap_is_too_close_even_with_a_new_first_word():
    assert openings.too_close("Today we share the latest search performance report with you.",
                              ["We share the latest search performance report with you today."])


def test_short_and_empty_cases():
    assert openings.too_close("Hi", ["Hi"])
    assert not openings.too_close("Anything at all.", [])
    assert not openings.too_close("", ["It is a pleasure."])


def _part(kind, text, status="review"):
    return {"kind": kind, "title": "", "text": text, "status": status, "optional": False}


def test_opening_of_a_client_uses_the_first_kept_section():
    c = {"parts": [_part("greeting", "Hi Ben,", "confirmed"), _part("section", "Old start. x", "deleted"),
                   _part("section", "New start here. More text.")]}
    assert openings.of_client(c) == "New start here."
    assert openings.of_client({"parts": [_part("greeting", "Hi,")]}) == ""
    assert openings.of_client({}) == ""


def test_opening_of_generated_sections():
    assert openings.of_sections([{"title": "", "text": ""}, {"title": "", "text": "Quick update. Rest."}]) == "Quick update."


def test_note_lists_the_others():
    n = openings.note(["It is a pleasure to connect.", "Hope you're well."])
    assert "It is a pleasure to connect." in n and "Hope you're well." in n
    assert "completely different" in openings.note(["x"], strong=True)
