import json
from io import BytesIO
from zipfile import ZipFile

from PIL import Image

from app.map_previews import MAP_PREVIEW_ARCHIVE, MAP_PREVIEW_INDEX, find_map_preview


def test_index_references_the_local_images_in_the_pack():
    rows = json.loads(MAP_PREVIEW_INDEX.read_text(encoding="utf-8"))["maps"]
    filenames = {f"{row['image']}.webp" for row in rows.values()}
    assert filenames
    with ZipFile(MAP_PREVIEW_ARCHIVE) as archive:
        assert filenames == set(archive.namelist())
        assert archive.testzip() is None


def test_index_prefers_the_archived_id_and_only_uses_an_unambiguous_name_without_id():
    assert find_map_preview("Skull Creek", (15000946,)).image == 15000946
    assert find_map_preview("Skull Creek", (15099999, 15000945)).image == 15000945
    assert find_map_preview("Skull Creek", ()) is None
    assert find_map_preview("Center Stage", ()).image == 15000132
    assert find_map_preview("Center Stage", (15099999,)) is None


def test_selected_map_image_is_webp_and_served_locally(client_factory):
    client, requests = client_factory()
    preview = find_map_preview("Skull Creek", (15000944,))
    response = client.get(f"/cartes/apercu/{preview.image}.webp")
    assert response.status_code == 200 and response.headers["content-type"] == "image/webp"
    with Image.open(BytesIO(response.content)) as image:
        image.load()
        assert image.format == "WEBP" and image.size == (preview.width, preview.height)
    assert requests == []
