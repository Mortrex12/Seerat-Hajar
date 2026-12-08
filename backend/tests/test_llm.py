from app.pipeline import llm, understand


def test_llm_off_keeps_rule_based_draft():
    assert llm.resolve_backend() == "off"
    assert llm.chat([{"role": "user", "content": "مرحبا"}]) is None
    u = understand.understand("رحنا سوق القيصرية في الهفوف")
    assert not u.llm_used and u.primary_place


def test_llm_reply_is_merged(monkeypatch):
    reply = ('هذا الناتج:\n{"title": "سوق القيصرية زمان", "summary": "ملخص.", "themes": ["تجارة"],'
             ' "places": [{"name": "سوق القيصرية", "context": "التسوق"}],'
             ' "people": [{"name": "أبو محمد", "role": "الأب"}], "terms": [], "events": []}')
    monkeypatch.setattr(llm, "chat", lambda messages, max_tokens=None: reply)
    u = understand.understand("رحنا سوق القيصرية مع أبوي")
    assert u.llm_used and u.title == "سوق القيصرية زمان"
    assert any(e["kind"] == "person" and e["text"] == "أبو محمد" for e in u.entities)
    assert "تجارة" in u.themes


def test_bad_llm_output_falls_back(monkeypatch):
    monkeypatch.setattr(llm, "chat", lambda messages, max_tokens=None: "لا أعرف")
    assert not understand.understand("رحنا سوق القيصرية").llm_used


def test_template_without_system_role_is_folded():
    class Tok:
        def apply_chat_template(self, messages, **kw):
            if any(m["role"] == "system" for m in messages):
                raise ValueError("System role not supported")
            return messages

    out = llm._apply_template(Tok(), [{"role": "system", "content": "S"}, {"role": "user", "content": "U"}])
    assert out == [{"role": "user", "content": "S\n\nU"}]


def test_arabic_comma_delimiters_and_joined_themes(monkeypatch):
    # Real ALLaM-7B output shape: "،" between fields, themes as one joined string.
    reply = ('{"title": "ذكريات من الأحساء القديمة",\n'
             '  "summary": "ذكريات عن الحياة اليومية، قبل ستين عاماً"،\n'
             '  "themes": ["النخيل، الصرام، التعليم التقليدي"],\n'
             '  "places": [], "people": [], "terms": [], "events": []}')
    monkeypatch.setattr(llm, "chat", lambda messages, max_tokens=None: reply)
    u = understand.understand("رحنا سوق القيصرية")
    assert u.llm_used and u.summary == "ذكريات عن الحياة اليومية، قبل ستين عاماً"
    assert {"النخيل", "الصرام", "التعليم التقليدي"} <= set(u.themes)


def test_themes_dedupe_definite_article(monkeypatch):
    monkeypatch.setattr(llm, "chat", lambda m, max_tokens=None: '{"themes": ["النخيل", "تعليم"]}')
    u = understand.understand("نطلع للنخل في موسم الصرام")  # lexicon already gives "نخيل"
    assert sum(t in ("نخيل", "النخيل") for t in u.themes) == 1


def test_whisper_leaves_small_gpu_to_allam(monkeypatch):
    import types, sys
    from app.pipeline import asr
    fake_torch = types.SimpleNamespace(cuda=types.SimpleNamespace(
        is_available=lambda: True,
        get_device_properties=lambda i: types.SimpleNamespace(total_memory=6 * 1024**3)))
    monkeypatch.setitem(sys.modules, "torch", fake_torch)
    monkeypatch.setattr(llm, "resolve_backend", lambda: "transformers")
    assert asr._gpu_reserved_for_llm() is True
    fake_torch.cuda.get_device_properties = lambda i: types.SimpleNamespace(total_memory=24 * 1024**3)
    assert asr._gpu_reserved_for_llm() is False
    monkeypatch.setattr(llm, "resolve_backend", lambda: "off")
    assert asr._gpu_reserved_for_llm() is False
