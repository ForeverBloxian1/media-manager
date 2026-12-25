from media_manager import console


def test_bar_fills_from_empty_to_full():
    assert console.fading_bar(0) == console.BLOCKS[0] * console.BAR_WIDTH
    assert console.fading_bar(1) == console.BLOCKS[-1] * console.BAR_WIDTH


def test_bar_only_grows():
    previous = [0] * console.BAR_WIDTH
    for step in range(101):
        levels = [console.BLOCKS.index(block) for block in console.fading_bar(step / 100)]
        assert len(levels) == console.BAR_WIDTH
        assert all(new >= old for new, old in zip(levels, previous))
        previous = levels


def test_bar_uses_plain_characters_when_needed():
    assert console.pick_blocks("utf-8") == console.BLOCKS
    assert console.pick_blocks("cp1252") == console.PLAIN_BLOCKS
    assert console.pick_blocks(None) == console.PLAIN_BLOCKS
