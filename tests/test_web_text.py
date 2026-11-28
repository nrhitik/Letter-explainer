from letter_explainer.web_text import html_to_sections

PAGE = """<html><head><title>Beispielseite</title></head><body>
<nav><a href="/">Start</a><a href="/x">Menü</a></nav>
<div class="cookie-banner"><p>Wir verwenden Cookies, um Ihnen ein schönes Erlebnis zu bieten.</p></div>
<main>
  <h1>Infor&shy;mationen zur Zahlung</h1>
  <p>Der Rund&shy;funk&shy;beitrag beträgt 18,36&nbsp;Euro pro Monat für eine <button data-glossary-id="w">Wohnung</button>
     und ist gesetzlich geregelt, auch ohne besondere Zahlungsaufforderung.</p>
  <p>zurück</p>
  <h2>Zahlungsrhythmus</h2>
  <ul><li>vierteljährlich 55,08 Euro</li><li>halbjährlich 110,16 Euro</li></ul>
  <span hidden>Erklärung im Tooltip</span>
</main>
<footer><p>Impressum Datenschutz Kontakt</p></footer>
</body></html>"""


def test_main_content_only_with_whole_words():
    title, sections = html_to_sections(PAGE)
    assert title == "Informationen zur Zahlung"  # soft hyphens removed
    first = sections[0]["text"]
    assert "für eine Wohnung und ist gesetzlich geregelt" in first  # the glossary button's word is kept
    assert "Rundfunkbeitrag beträgt 18,36 Euro" in first
    text = " ".join(s["text"] for s in sections)
    for noise in ("Cookies", "Menü", "Impressum", "zurück", "Tooltip"):
        assert noise not in text
    assert sections[1] == {"heading": "Zahlungsrhythmus", "text": "vierteljährlich 55,08 Euro\nhalbjährlich 110,16 Euro"}


def test_text_in_a_shown_template_is_read_but_not_in_a_hidden_one():
    page = ('<main><e-intro><template shadowrootmode="open"><h1>Zusatzbeitragssatz</h1><p>Jede Krankenkasse legt '
            'ihren Zusatzbeitragssatz selbst fest.</p></template></e-intro><template><p>Vorlage, nie angezeigt.</p>'
            '</template></main>')
    title, sections = html_to_sections(page)
    assert title == "Zusatzbeitragssatz" and "selbst fest" in sections[0]["text"]
    assert "Vorlage" not in sections[0]["text"]


def test_noise_is_matched_by_name_parts():
    from letter_explainer.web_text import is_noise

    assert is_noise("site-header") and is_noise("cookie_banner x") and is_noise("breadcrumbs")
    assert not is_noise("jnheader") and not is_noise("main-bar textBlock")


def test_a_page_wrapped_in_a_noisy_container_is_still_read():
    words = " ".join(["Der Zusatzbeitrag wird von jeder Krankenkasse selbst festgelegt."] * 6)
    page = f'<html><body><div class="page-with-header"><main><h1>Zusatzbeitrag</h1><p>{words}</p></main></div></body></html>'
    title, sections = html_to_sections(page)
    assert title == "Zusatzbeitrag" and "selbst festgelegt" in sections[0]["text"]
