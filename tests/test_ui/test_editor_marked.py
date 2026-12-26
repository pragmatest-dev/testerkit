"""A word in backticks in a message is shown in the mono style, without the marks."""

from testerkit.ui.editor.elements import segments


def test_backticks_mark_a_word() -> None:
    assert segments("Set `load` or `vin`.") == [
        ("Set ", False),
        ("load", True),
        (" or ", False),
        ("vin", True),
        (".", False),
    ]
    assert segments("plain") == [("plain", False)]
    assert segments("one ` mark") == [("one ` mark", False)]
