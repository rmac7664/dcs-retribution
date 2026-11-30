"""Campaign files that still name the Falklands load the South Atlantic theater."""

from game.theater.theaterloader import TheaterLoader


def test_old_falklands_name_finds_the_south_atlantic_folder() -> None:
    loader = TheaterLoader("falklands")
    assert loader.descriptor_path.exists()
    assert loader.name == "south atlantic"
