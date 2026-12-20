import subprocess

from supportdesk import trials

PAGE = """<script>DP charges \u20b916.5</script>
<p>DP charges</p> <b>Depository: &#8377; 3.5</b> Groww: \u20b9 16.5 <p>GST 18%</p>"""


def test_SRC_05_figure_must_be_near_its_label():
    text = trials.visible_text("DP charges ₹16.5" + " x" * 200 + " Pledge ₹20")
    assert trials.near(text, "DP charges", "₹16.5")
    assert not trials.near(text, "DP charges", "₹20")


def test_figure_must_match_exactly():
    assert not trials.near("Brokerage ₹200", "Brokerage", "₹20")
    assert not trials.near("Brokerage ₹20.5", "Brokerage", "₹20")
    assert trials.near("Brokerage is ₹20.", "Brokerage", "₹20")


def test_scripts_are_ignored_and_spacing_is_unified():
    text = trials.visible_text(PAGE)
    assert text.count("DP charges") == 1
    assert "₹3.5" in text and "₹16.5" in text


def test_SRC_01_a_refused_page_is_reported_not_raised(monkeypatch):
    def refuse(url):
        raise subprocess.CalledProcessError(22, "curl")

    monkeypatch.setattr(trials, "fetch", refuse)
    report = trials.pages()
    assert report["ok"] is False
    assert all(p["detail"] == "CalledProcessError 22" for p in report["pages"].values())


def test_SRC_02_a_page_without_the_figures_fails(monkeypatch):
    monkeypatch.setattr(trials, "fetch", lambda url: "<p>Please verify you are human</p>")
    assert trials.pages()["ok"] is False


def test_reviews_trial_never_returns_review_text(monkeypatch):
    def broken(*args, **kwargs):
        raise ValueError("a review body")

    monkeypatch.setattr(trials.urllib.request, "urlopen", broken)
    assert trials.reviews() == {"ok": False, "detail": "ValueError"}
