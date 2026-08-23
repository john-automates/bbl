from bbl.hms import decode_item, decode_list, wiki_id


def test_wiki_id_known_humidity():
    assert wiki_id(0x07002000, 0x00020025) == "0700_2000_0002_0025"


def test_decode_item_text():
    rec = decode_item({"attr": 0x07002000, "code": 0x00020025})
    assert rec["id"] == "0700_2000_0002_0025"
    assert "humidity" in rec["text"].lower()
    assert rec["wiki"].endswith(rec["id"])
    assert rec["advisory"] is True


def test_decode_list_empty():
    assert decode_list([]) == []
    assert decode_list(None) == []


def test_unknown_code_still_has_wiki():
    rec = decode_item({"attr": 1, "code": 2})
    assert rec["id"]
    assert rec["wiki"].startswith("https://wiki.bambulab.com/")


def test_live_h2c_humidity_is_advisory():
    rec = decode_item({"attr": 117449472, "code": 131109})
    assert rec["id"] == "0700_2300_0002_0025"
    assert rec["advisory"] is True
    assert "humidity" in rec["text"].lower()
