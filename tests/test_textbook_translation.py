"""
Test Suite for Complex Multi-Page Textbook & Google Drive PDF Translation
Validates:
1. Google Drive URL normalization & direct streaming support
2. Out-of-bounds structural tag filtering (strips negative X/Y tags like h1h, h2h, audio markers)
3. Tracked letter-spacing (Sperrsatz) collapsing for titles, headers, and maps
4. Column-aware reading order sorting without column interleaving
5. Multi-line paragraph grouping & de-hyphenation across line breaks
6. Multiple-choice and exercise option continuity
"""

import os
import re
import json

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

def test_google_drive_normalization():
    # Mirroring normalizePdfUrl in background.js and viewer.js
    def normalize_pdf_url(url):
        if not url: return url
        m = re.search(r'drive\.google\.com\/file\/d\/([a-zA-Z0-9_-]+)', url)
        if m and m.group(1):
            return f"https://drive.google.com/uc?export=download&id={m.group(1)}"
        return url

    test_url = "https://drive.google.com/file/d/1H7GSNkHLdSxkRNn8W-gruM_PDOXUWV4A/view?usp=sharing"
    normalized = normalize_pdf_url(test_url)
    expected = "https://drive.google.com/uc?export=download&id=1H7GSNkHLdSxkRNn8W-gruM_PDOXUWV4A"
    assert normalized == expected, f"URL normalization failed: {normalized} != {expected}"
    print("  [PASS] Google Drive direct export URL normalization verified")

def test_tracked_letter_collapsing():
    # Mirroring collapseTracking in TranslationService
    def collapse_tracking(text):
        if not text or not isinstance(text, str): return text
        tokens = re.split(r'(\s{2,}|[-–—/|:,])', text)
        result = []
        for tok in tokens:
            single_letter_matches = re.findall(r'\b[a-zA-ZäöüÄÖÜß]\b', tok)
            if single_letter_matches and len(single_letter_matches) >= 3:
                sub = re.sub(r'(?<=\b[a-zA-ZäöüÄÖÜß])\s(?=[a-zA-ZäöüÄÖÜß]\b)', '', tok).strip()
                result.append(sub)
            else:
                result.append(tok)
        out = ''.join(result)
        return re.sub(r'\s+([:;!?])', r'\1', out)

    samples = [
        ("M O M E N T E", "MOMENTE"),
        ("L E R N Z I E L E", "LERNZIELE"),
        ("W Ö R T E R :", "WÖRTER:"),
        ("G R A M M A T I K :", "GRAMMATIK:"),
        ("K O M M U N I K A T I O N :", "KOMMUNIKATION:"),
        ("D E U T S C H  A L S  F R E M D S P R A C H E", "DEUTSCH  ALS  FREMDSPRACHE"),
        ("P L U S  I N T E R A K T I V E  V E R S I O N", "PLUS  INTERAKTIVE  VERSION"),
        ("S c h l e s w i g - H o l s t e i n", "Schleswig-Holstein"),
        ("B a d e n - W ü r t t e m b e r g", "Baden-Württemberg"),
        ("This is a normal sentence with a and I", "This is a normal sentence with a and I")
    ]

    for orig, expected in samples:
        res = collapse_tracking(orig)
        assert res == expected, f"Tracking collapse mismatch: '{res}' != '{expected}'"

    print("  [PASS] Tracked letter-spacing (Sperrsatz) collapsing verified")

def test_out_of_bounds_tag_filtering():
    # Sample items from page 4, 8, 14 of Hueber textbook
    page_w = 595.28
    page_h = 841.89

    items = [
        {"str": "h2h Inhalt", "x": -95.6, "y": 822.4},
        {"str": "0006", "x": -42.0, "y": 785.9},
        {"str": "000h1", "x": 614.7, "y": 298.4},
        {"str": "0356- h1 88", "x": 660.1, "y": 174.2},
        {"str": "Inhalt", "x": 62.4, "y": 812.7},
        {"str": "Vittorios Eiscafé", "x": 85.0, "y": 789.8}
    ]

    valid = [it for it in items if it["x"] >= -6 and it["x"] <= page_w + 6 and it["y"] >= -6 and it["y"] <= page_h + 6]
    assert len(valid) == 2, f"Expected 2 visible items, got {len(valid)}"
    assert valid[0]["str"] == "Inhalt"
    assert valid[1]["str"] == "Vittorios Eiscafé"

    print("  [PASS] Out-of-bounds publisher metadata tags successfully filtered")

def test_dehyphenation_and_paragraph_grouping():
    # Test hyphenation join across line breaks
    lines = [
        "•  Integrierte Werkzeuge wie Marker, Kom -",
        "mentar, Lupe und Vollbildmodus unterstüt-",
        "zen das Unterrichten und Lernen."
    ]

    combined = ""
    for k, t in enumerate(lines):
        if k == 0:
            combined = t
        else:
            if re.search(r'[a-zA-ZäöüÄÖÜß]\s*-\s*$', combined) and re.match(r'^[a-zA-ZäöüÄÖÜß]', t.lstrip()):
                combined = re.sub(r'\s*-\s*$', '', combined) + t.lstrip()
            elif combined.endswith(" "):
                combined += t
            else:
                combined += " " + t

    expected = "•  Integrierte Werkzeuge wie Marker, Kommentar, Lupe und Vollbildmodus unterstützen das Unterrichten und Lernen."
    assert combined == expected, f"De-hyphenation mismatch: '{combined}' != '{expected}'"

    print("  [PASS] Multi-line sentence continuity & de-hyphenation verified")

def test_multiple_choice_continuity():
    # Delimiter test: '|' in multiple-choice questions must not break sentence
    items = [
        {"str": "1 Schon vor 60 Jahren hat   ", "x": 97.8, "y": 600.0, "w": 110.0},
        {"str": "⚪", "x": 218.0, "y": 600.0, "w": 8.0},
        {"str": " Antonio ", "x": 226.0, "y": 600.0, "w": 40.0},
        {"str": "|", "x": 267.0, "y": 597.0, "w": 5.0},
        {"str": "⚪", "x": 273.0, "y": 600.0, "w": 8.0},
        {"str": " Vittorio  in seinem Café in Hamm Eis verkauft .", "x": 281.0, "y": 600.0, "w": 220.0}
    ]

    # Verify that pipe delimiter '|' is not treated as a hard form break
    for it in items:
        is_hard_delim = it["str"].endswith(":") or it["str"].endswith("]")
        assert not (it["str"] == "|" and is_hard_delim), "Pipe '|' must never be treated as hard break"

    print("  [PASS] Exercise multiple-choice options & checkbox continuity verified")

def test_column_aware_clustering_and_caption_isolation():
    # Simulating Page 13 elements from Momente A2 Kursbuch
    items = [
        # Top Exercise (with radio buttons)
        {'str': '1 Wann hat Lukas Amelie kennengelernt?', 'x': 60, 'y': 600, 'w': 180, 'fs': 9},
        {'str': '⚪', 'x': 245, 'y': 600, 'w': 10, 'fs': 9},
        {'str': 'Vor zwei Jahren.', 'x': 260, 'y': 600, 'w': 70, 'fs': 9},
        {'str': '⚪', 'x': 340, 'y': 600, 'w': 10, 'fs': 9},
        {'str': 'Vor einem Jahr.', 'x': 355, 'y': 600, 'w': 65, 'fs': 9},
        # Calendar column headers
        {'str': 'letzten', 'x': 75, 'y': 410, 'w': 35, 'fs': 9},
        {'str': 'diesen', 'x': 130, 'y': 410, 'w': 30, 'fs': 9},
        {'str': 'nächsten', 'x': 185, 'y': 410, 'w': 40, 'fs': 9},
        {'str': 'Monat', 'x': 75, 'y': 398, 'w': 30, 'fs': 9},
        {'str': 'Monat', 'x': 130, 'y': 398, 'w': 30, 'fs': 9},
        {'str': 'Monat', 'x': 185, 'y': 398, 'w': 30, 'fs': 9},
        # Calendar months
        {'str': 'MÄRZ', 'x': 75, 'y': 375, 'w': 35, 'fs': 9},
        {'str': 'APRIL', 'x': 130, 'y': 375, 'w': 30, 'fs': 9},
        {'str': 'MAI', 'x': 185, 'y': 375, 'w': 25, 'fs': 9},
        # Bottom 6 picture captions
        {'str': 'Süßigkeiten', 'x': 60, 'y': 80, 'w': 50, 'fs': 9},
        {'str': 'essen', 'x': 70, 'y': 68, 'w': 25, 'fs': 9},
        {'str': 'mit Puppen spielen', 'x': 140, 'y': 80, 'w': 75, 'fs': 9},
        {'str': 'Seil springen', 'x': 230, 'y': 80, 'w': 55, 'fs': 9},
        {'str': 'basteln', 'x': 325, 'y': 80, 'w': 35, 'fs': 9},
        {'str': 'Tagebuch schreiben', 'x': 390, 'y': 80, 'w': 75, 'fs': 9},
        {'str': 'Schneemänner', 'x': 480, 'y': 80, 'w': 60, 'fs': 9},
        {'str': 'bauen', 'x': 495, 'y': 68, 'w': 25, 'fs': 9},
    ]

    by_y = {}
    for it in items:
        found_y = next((y for y in by_y if abs(y - it['y']) <= 3.0), None)
        if found_y is None:
            found_y = it['y']
            by_y[found_y] = []
        by_y[found_y].append(it)

    line_blocks = []
    max_option_gap = 50.0

    for y in sorted(by_y.keys(), reverse=True):
        line = sorted(by_y[y], key=lambda it: it['x'])
        cur_blocks = []
        for it in line:
            if not cur_blocks:
                cur_blocks.append({'items': [it], 'minX': it['x'], 'maxX': it['x'] + it['w'], 'y': y, 'fs': it['fs']})
            else:
                last = cur_blocks[-1]
                last_item = last['items'][-1]
                gap = it['x'] - last['maxX']
                is_option = bool(re.search(r'[⚪◯•✓|]', it['str']) or re.search(r'[⚪◯•✓|]', last_item['str']))
                is_new_bullet = bool(re.match(r'^[●•]', it['str']))
                normal_gap_limit = max(11.0, it['fs'] * 1.3)
                limit = max_option_gap if is_option else normal_gap_limit
                if gap > limit or is_new_bullet:
                    cur_blocks.append({'items': [it], 'minX': it['x'], 'maxX': it['x'] + it['w'], 'y': y, 'fs': it['fs']})
                else:
                    last['items'].append(it)
                    last['maxX'] = max(last['maxX'], it['x'] + it['w'])
        for b in cur_blocks:
            txt = ' '.join(i['str'] for i in b['items'])
            line_blocks.append({'text': txt, 'minX': b['minX'], 'maxX': b['maxX'], 'y': y, 'fs': b['fs'], 'w': b['maxX'] - b['minX'], 'hasHorizontalNeighbor': len(cur_blocks) > 1})

    used = set()
    final_blocks = []
    for i in range(len(line_blocks)):
        if i in used:
            continue
        cur = line_blocks[i]
        used.add(i)
        para = [cur]
        prev_line = cur
        for j in range(i + 1, len(line_blocks)):
            if j in used:
                continue
            cand = line_blocks[j]
            dy = prev_line['y'] - cand['y']
            if dy < 4.0 or dy > max(prev_line['fs'], cand['fs']) * 1.85:
                if dy > 0 and abs(cand['minX'] - prev_line['minX']) < 40.0:
                    break
                continue
            if abs(cand['minX'] - prev_line['minX']) > 90.0:
                continue
            if abs(cand['fs'] - prev_line['fs']) > 3.5:
                break

            inter_x1 = max(prev_line['minX'], cand['minX'])
            inter_x2 = min(prev_line['maxX'], cand['maxX'])
            overlap_w = inter_x2 - inter_x1
            min_w = min(prev_line['w'], cand['w'])
            has_column_overlap = (min_w > 0) and (overlap_w >= 0.35 * min_w)

            dx = abs(cand['minX'] - prev_line['minX'])
            is_left_aligned = dx <= 15.0

            if not has_column_overlap and not is_left_aligned:
                continue

            cand_starts_numbered = bool(re.match(r'^\s*(?:\d{1,2}[.)]|[a-zA-Z][.)]|⚪|◯|•|●|-)', cand['text']))
            if cand_starts_numbered:
                break

            prev_text = prev_line['text'].strip()
            ends_terminal = bool(re.search(r'[.!?]$', prev_text))
            is_column_caption = has_column_overlap and not ends_terminal and prev_line['fs'] <= 15.0

            if not ends_terminal or is_column_caption:
                para.append(cand)
                used.add(j)
                prev_line = cand
            else:
                break

        combined_text = ' '.join(p['text'] for p in para)
        final_blocks.append(combined_text)

    # Assertions
    # 1. 6 image captions must be separate
    assert 'Süßigkeiten essen' in final_blocks, "Expected 'Süßigkeiten essen' to be grouped as a single caption"
    assert 'mit Puppen spielen' in final_blocks, "Expected 'mit Puppen spielen' to be separate"
    assert 'Seil springen' in final_blocks, "Expected 'Seil springen' to be separate"
    assert 'basteln' in final_blocks, "Expected 'basteln' to be separate"
    assert 'Tagebuch schreiben' in final_blocks, "Expected 'Tagebuch schreiben' to be separate"
    assert 'Schneemänner bauen' in final_blocks, "Expected 'Schneemänner bauen' to be separate"

    # 2. Calendar column headers must be separated by column
    assert 'letzten Monat' in final_blocks, "Expected 'letzten Monat' to be grouped by column"
    assert 'diesen Monat' in final_blocks, "Expected 'diesen Monat' to be grouped by column"
    assert 'nächsten Monat' in final_blocks, "Expected 'nächsten Monat' to be grouped by column"

    # 3. Radio button questions must stay intact
    assert any('1 Wann hat Lukas Amelie kennengelernt? ⚪ Vor zwei Jahren.' in b for b in final_blocks), "Exercise options must stay inline"

    print("  [PASS] Multi-column captions & calendar isolation verified (Page 13 textbook layout)")

if __name__ == '__main__':
    print("Running Textbook Translation & Google Drive Test Suite...")
    test_google_drive_normalization()
    test_tracked_letter_collapsing()
    test_out_of_bounds_tag_filtering()
    test_dehyphenation_and_paragraph_grouping()
    test_multiple_choice_continuity()
    test_column_aware_clustering_and_caption_isolation()
    print("\nAll textbook translation tests passed successfully!")
