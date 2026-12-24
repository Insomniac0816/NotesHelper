"""Notebook summaries, the cover gallery (stills, animations, videos), duplicate and delete
with files."""

from pathlib import Path

import pytest
from PySide6.QtGui import QColor, QImage

from animated_images import animated_gif, animated_webp
from notes_helper.core.model import NodeType, Style
from notes_helper.db import Repository, connect
from notes_helper.db.files import (
    delete_note,
    delete_notebook,
    duplicate_notebook,
    note_dir,
    unique_copy_name,
)
from notes_helper.ui.library.cover_gallery import (
    MAX_ANIMATED_BYTES,
    MAX_SIDE,
    VIDEO_MESSAGE,
    CoverGallery,
    CoverImageError,
    is_animated,
    looks_like_video,
    too_big_message,
)


@pytest.fixture
def repo() -> Repository:
    return Repository(connect())


def _note_with_files(repo: Repository, library: Path, notebook_id: int) -> int:
    note = repo.create_note(notebook_id, "Memory")
    folder = note_dir(library, note.id)
    (folder / "images").mkdir(parents=True)
    (folder / "source.pdf").write_bytes(b"%PDF-1.4")
    (folder / "images" / "a.png").write_bytes(b"png")
    repo.update_note(note.id, source_file=f"notes/{note.id}/source.pdf")
    top = repo.add_node(note.id, NodeType.CHAPTER, "Memory", source_page=1)
    repo.add_node(note.id, NodeType.LINE, "Cache", parent_id=top.id, style=Style(colour="red"))
    repo.add_node(
        note.id,
        NodeType.IMAGE,
        "Diagram",
        parent_id=top.id,
        image_path=f"notes/{note.id}/images/a.png",
    )
    return note.id


def test_summaries_count_notes_and_figures(repo: Repository, tmp_path: Path) -> None:
    book = repo.create_notebook("Computer")
    empty = repo.create_notebook("Empty")
    _note_with_files(repo, tmp_path, book.id)
    summaries = {s.notebook.id: s for s in repo.notebook_summaries()}
    assert (summaries[book.id].notes, summaries[book.id].figures) == (1, 1)
    assert (summaries[empty.id].notes, summaries[empty.id].figures) == (0, 0)


def test_duplicate_copies_notes_nodes_and_files(repo: Repository, tmp_path: Path) -> None:
    book = repo.create_notebook("Computer", "abc.jpg")
    old_note = _note_with_files(repo, tmp_path, book.id)
    copy = duplicate_notebook(repo, book.id, tmp_path)
    assert copy.name == "Computer (copy)" and copy.cover == "abc.jpg"
    [note] = repo.list_notes(copy.id)
    assert note.id != old_note and note.source_file == f"notes/{note.id}/source.pdf"
    [top] = repo.load_tree(note.id)
    line, image = top.children
    assert line.node.style == Style(colour="red") and top.node.source_page == 1
    assert image.node.image_path == f"notes/{note.id}/images/a.png"
    assert (tmp_path / image.node.image_path).read_bytes() == b"png"
    assert (tmp_path / "notes" / str(old_note) / "images" / "a.png").is_file()


def test_delete_removes_files_but_keeps_cover(repo: Repository, tmp_path: Path) -> None:
    repo.add_cover_image("abc.jpg", "hash")
    book = repo.create_notebook("Computer", "abc.jpg")
    note_id = _note_with_files(repo, tmp_path, book.id)
    delete_notebook(repo, book.id, tmp_path)
    assert repo.get_notebook(book.id) is None
    assert not note_dir(tmp_path, note_id).exists()
    assert [c.file_name for c in repo.list_cover_images()] == ["abc.jpg"]


def test_delete_note_removes_its_nodes_and_files(repo: Repository, tmp_path: Path) -> None:
    book = repo.create_notebook("Computer")
    gone = _note_with_files(repo, tmp_path, book.id)
    kept = _note_with_files(repo, tmp_path, book.id)
    delete_note(repo, gone, tmp_path)
    assert [note.id for note in repo.list_notes(book.id)] == [kept]
    assert repo.load_tree(gone) == []
    assert not note_dir(tmp_path, gone).exists()
    assert (note_dir(tmp_path, kept) / "source.pdf").exists()
    assert repo.get_notebook(book.id) is not None


def test_removing_a_cover_resets_notebooks(repo: Repository) -> None:
    repo.add_cover_image("abc.jpg", "hash")
    a = repo.create_notebook("A", "abc.jpg")
    b = repo.create_notebook("B", "color:#112233")
    repo.delete_cover_image("abc.jpg")
    assert repo.get_notebook(a.id).cover is None  # type: ignore[union-attr]
    assert repo.get_notebook(b.id).cover == "color:#112233"  # type: ignore[union-attr]


def _photo(path: Path, width: int, height: int, colour: str = "#336699") -> Path:
    image = QImage(width, height, QImage.Format.Format_RGB32)
    image.fill(QColor(colour))
    assert image.save(str(path))
    return path


def test_gallery_scales_dedupes_and_survives_original(tmp_path: Path) -> None:
    db = tmp_path / "library.db"
    gallery = CoverGallery(Repository(connect(db)), tmp_path)
    original = _photo(tmp_path / "big.png", 3200, 1000)
    first = gallery.add(original)
    assert gallery.add(original) == first
    stored = QImage(str(gallery.path(first.file_name)))
    assert max(stored.width(), stored.height()) == MAX_SIDE
    original.unlink()
    reopened = CoverGallery(Repository(connect(db)), tmp_path)
    assert [p.file_name for p in reopened.photos()] == [first.file_name]
    assert reopened.path(first.file_name).is_file()


def test_gallery_rejects_unreadable_file(tmp_path: Path) -> None:
    repo = Repository(connect())
    bad = tmp_path / "notes.png"
    bad.write_text("not an image")
    with pytest.raises(CoverImageError):
        CoverGallery(repo, tmp_path).add(bad)
    assert repo.list_cover_images() == []


def test_gallery_remove_deletes_copy(tmp_path: Path) -> None:
    repo = Repository(connect())
    gallery = CoverGallery(repo, tmp_path)
    photo = gallery.add(_photo(tmp_path / "p.png", 10, 10))
    book = repo.create_notebook("A", photo.file_name)
    gallery.remove(photo.file_name)
    assert not gallery.path(photo.file_name).exists()
    assert repo.get_notebook(book.id).cover is None  # type: ignore[union-attr]


# Animated pictures and videos


def test_gallery_keeps_animated_gif_as_it_is(tmp_path: Path) -> None:
    gallery = CoverGallery(Repository(connect()), tmp_path)
    data = animated_gif(2400, 30, ["#ff0000", "#00ff00", "#0000ff"])
    source = tmp_path / "dance.gif"
    source.write_bytes(data)
    image = gallery.add(source)
    assert image.file_name.endswith(".gif") and is_animated(image.file_name)
    assert gallery.path(image.file_name).read_bytes() == data  # not scaled or re-encoded
    assert gallery.add(source) == image


def test_gallery_keeps_animated_webp(tmp_path: Path) -> None:
    gallery = CoverGallery(Repository(connect()), tmp_path)
    data = animated_webp(40, 30, ["#ff0000", "#00ff00"])
    source = tmp_path / "loop.webp"
    source.write_bytes(data)
    image = gallery.add(source)
    assert image.file_name.endswith(".webp") and is_animated(image.file_name)
    assert gallery.path(image.file_name).read_bytes() == data


def test_single_frame_gif_is_a_still_photo(tmp_path: Path) -> None:
    gallery = CoverGallery(Repository(connect()), tmp_path)
    source = tmp_path / "still.gif"
    source.write_bytes(animated_gif(20, 20, ["#ff0000"]))
    image = gallery.add(source)
    assert not is_animated(image.file_name)
    assert image.file_name.endswith((".jpg", ".png"))


def test_animated_picture_over_the_limit_is_refused(tmp_path: Path) -> None:
    repo = Repository(connect())
    data = animated_gif(40, 40, ["#ff0000", "#00ff00"])
    gallery = CoverGallery(repo, tmp_path, max_animated_bytes=len(data) - 1)
    source = tmp_path / "big.gif"
    source.write_bytes(data)
    with pytest.raises(CoverImageError) as raised:
        gallery.add(source)
    assert "Choose a smaller GIF or WebP" in str(raised.value)
    assert repo.list_cover_images() == []
    assert not (tmp_path / "covers").exists() or list((tmp_path / "covers").iterdir()) == []


def test_too_big_message_names_the_limit() -> None:
    assert "over 20 MB" in too_big_message(MAX_ANIMATED_BYTES)


@pytest.mark.parametrize(
    ("name", "head"),
    [
        ("clip.mp4", b"\x00\x00\x00\x18ftypmp42\x00\x00\x00\x00"),
        ("clip.mov", b"\x00\x00\x00\x14ftypqt  \x00\x00\x00\x00"),
        ("clip.webm", b"\x1a\x45\xdf\xa3\x01\x00\x00\x00"),
        ("clip.avi", b"RIFF\x00\x00\x00\x00AVI LIST"),
        ("renamed.png", b"\x00\x00\x00\x18ftypisom\x00\x00\x00\x00"),
        ("clip.mkv", b"not a known header"),
    ],
)
def test_videos_get_their_own_message(tmp_path: Path, name: str, head: bytes) -> None:
    repo = Repository(connect())
    source = tmp_path / name
    source.write_bytes(head + b"\x00" * 64)
    with pytest.raises(CoverImageError) as raised:
        CoverGallery(repo, tmp_path).add(source)
    assert str(raised.value) == VIDEO_MESSAGE
    assert repo.list_cover_images() == []


def test_heic_photo_is_not_a_video() -> None:
    assert not looks_like_video(b"\x00\x00\x00\x18ftypheic\x00\x00\x00\x00", "photo.heic")


def test_duplicate_keeps_the_cover_focus(repo: Repository, tmp_path: Path) -> None:
    book = repo.create_notebook("Computer", "abc.jpg", (0.5, 0.1))
    copy = duplicate_notebook(repo, book.id, tmp_path)
    assert copy.cover_focus == (0.5, 0.1)


def test_duplicate_keeps_the_order_of_notes(repo: Repository, tmp_path: Path) -> None:
    book = repo.create_notebook("Computer")
    later = repo.create_note(book.id, "Chapter 10")
    earlier = repo.create_note(book.id, "Chapter 4")
    repo.move_note(earlier.id, 0)
    copy = duplicate_notebook(repo, book.id, tmp_path)
    assert [n.title for n in repo.list_notes(copy.id)] == ["Chapter 4", "Chapter 10"]
    assert later.id != earlier.id


def test_duplicate_keeps_the_card_colour(repo: Repository, tmp_path: Path) -> None:
    """Task 7.9: the card colour is notebook data, copied with the notebook."""
    book = repo.create_notebook("Computer", card_colour="#22c55e")
    copy = duplicate_notebook(repo, book.id, tmp_path)
    assert copy.card_colour == "#22c55e"
    assert repo.get_notebook(book.id) == book  # the original keeps its own


def test_duplicate_keeps_the_tags(repo: Repository, tmp_path: Path) -> None:
    """Task 8.15: tags are notebook data, copied with the notebook."""
    book = repo.create_notebook("Computer")
    tag = repo.create_tag("Sem 2", "tag_blue")
    repo.set_notebook_tag(book.id, tag.id, True)
    copy = duplicate_notebook(repo, book.id, tmp_path)
    assert repo.notebook_tags(copy.id) == [tag]
    assert repo.notebook_tags(book.id) == [tag]


def test_copies_are_numbered_when_the_name_is_taken(repo: Repository, tmp_path: Path) -> None:
    """Task 7.10: "(copy)", then "(copy 2)", "(copy 3)"; a free number is used again."""
    book = repo.create_notebook("Computer")
    names = [duplicate_notebook(repo, book.id, tmp_path).name for _ in range(3)]
    assert names == ["Computer (copy)", "Computer (copy 2)", "Computer (copy 3)"]
    [second] = [b for b in repo.list_notebooks() if b.name == "Computer (copy 2)"]
    repo.delete_notebook(second.id)
    assert unique_copy_name(repo, "Computer") == "Computer (copy 2)"
    assert unique_copy_name(repo, "Physics") == "Physics (copy)"
    copy_of_copy = repo.get_notebook(duplicate_notebook(repo, book.id, tmp_path).id)
    assert copy_of_copy is not None and copy_of_copy.name == "Computer (copy 2)"
