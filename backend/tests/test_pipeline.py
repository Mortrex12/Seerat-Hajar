import tempfile
from pathlib import Path

from app.pipeline import audio, vad
from app.pipeline.understand import detect_period, hijri_to_gregorian_year, rule_based

from .conftest import FIXTURES


def test_clean_and_vad_removes_silence():
    with tempfile.TemporaryDirectory() as d:
        wav = Path(d) / "clean.wav"
        audio.to_clean_wav(FIXTURES / "story.m4a", wav)
        samples = audio.read_wav(wav)
    duration = samples.size / audio.SAMPLE_RATE
    chunks, method = vad.detect(samples, max_seconds=8)
    speech = sum(c.dur for c in chunks)
    assert method == "silero"
    assert len(chunks) >= 2, chunks
    assert all(c.dur <= 8.01 for c in chunks)
    assert 0.3 * duration < speech < 0.95 * duration  # the 3 s and 4 s pauses are dropped


def test_pack_chunks_respects_max_window():
    regions = [vad.Region(0, 10), vad.Region(10.5, 20), vad.Region(21, 70)]
    chunks = vad.pack_chunks(regions, max_seconds=28)
    assert all(c.dur <= 28.0001 for c in chunks)
    assert chunks[0].start == 0 and chunks[-1].end == 70


def test_places_terms_and_period():
    text = "رحنا بالقيصرية وبعدين لقصر إبراهيم، وكان الصرام في النخل سنة ١٣٧٥هـ والعيش الحساوي غالي"
    u = rule_based(text)
    slugs = {e["place_slug"] for e in u.entities if e["kind"] == "place"}
    assert {"suq-al-qaysariyah", "qasr-ibrahim"} <= slugs
    assert u.primary_place in slugs
    terms = {e["text"] for e in u.entities if e["kind"] == "term"}
    assert {"صرام", "عيش حساوي"} <= terms
    assert u.year_from == hijri_to_gregorian_year(1375) == 1956
    assert "نخيل" in u.themes


def test_period_decade_and_no_false_year():
    assert detect_period("في الستينات كنا نروح العقير")[1:] == (1960, 1969)
    assert detect_period("عندنا 1200 نخلة")[0] is None
    assert detect_period("ولدت 1950 م")[1] == 1950


def test_city_name_does_not_beat_specific_place():
    u = rule_based("في الهفوف الهفوف الهفوف كنا نلعب جنب قصر خزام")
    assert u.primary_place == "qasr-khuzam"
