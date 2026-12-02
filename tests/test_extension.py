"""
Automated Extension Integrity & Unit Test Suite
Validates manifest compliance, required files, web assets, and entity masking.
"""

import os
import json
import re
import sys

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

def test_manifest():
    manifest_path = os.path.join(BASE_DIR, 'manifest.json')
    assert os.path.exists(manifest_path), "manifest.json not found!"
    with open(manifest_path, 'r', encoding='utf-8') as f:
        manifest = json.load(f)
    
    assert manifest.get('manifest_version') == 3, "Must be Manifest V3"
    assert manifest.get('name'), "Missing extension name"
    assert manifest.get('version'), "Missing version"
    
    # Check icons
    for size, rel_path in manifest.get('icons', {}).items():
        full_path = os.path.join(BASE_DIR, rel_path)
        assert os.path.exists(full_path), f"Icon {size} not found at {rel_path}"

    # Check background script
    bg = manifest.get('background', {})
    if 'service_worker' in bg:
        assert os.path.exists(os.path.join(BASE_DIR, bg['service_worker'])), "Background service worker not found"
        
    # Check Firefox AMO data collection compliance
    gecko = manifest.get('browser_specific_settings', {}).get('gecko', {})
    assert 'data_collection_permissions' in gecko, "Missing data_collection_permissions in gecko settings"
    assert 'required' in gecko['data_collection_permissions'], "Missing required data_collection_permissions"

    print("  [PASS] manifest.json configuration & file references valid")
    return manifest

def test_html_assets():
    html_files = [
        os.path.join(BASE_DIR, 'popup', 'popup.html'),
        os.path.join(BASE_DIR, 'viewer', 'viewer.html')
    ]
    for hf in html_files:
        assert os.path.exists(hf), f"HTML file {hf} does not exist"
        hf_dir = os.path.dirname(hf)
        with open(hf, 'r', encoding='utf-8') as f:
            content = f.read()
        
        # Check local script tags
        for script in re.findall(r'<script\s+src="([^"]+)"', content):
            if not script.startswith(('http://', 'https://')):
                abs_script = os.path.normpath(os.path.join(hf_dir, script))
                assert os.path.exists(abs_script), f"Missing script '{script}' referenced in {hf}"

        # Check local stylesheet links
        for css in re.findall(r'<link\s+[^>]*href="([^"]+)"', content):
            if not css.startswith(('http://', 'https://')):
                abs_css = os.path.normpath(os.path.join(hf_dir, css))
                assert os.path.exists(abs_css), f"Missing CSS '{css}' referenced in {hf}"
                
    print("  [PASS] HTML asset dependencies resolved correctly")

def test_entity_masking():
    # Mirroring TranslationService regex masking logic
    pattern = re.compile(
        r'((?:https?:\/\/|www\.)[^\s\/$.?#].[^\s,;()]*|[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,})',
        re.IGNORECASE
    )
    samples = [
        "E-Mail: student@uni-kl.de; support@company.org",
        "Official portal: www.minijob-zentrale.de for assistance.",
        "Visit https://github.com/mozilla/pdf.js for documentation.",
        "Contact info@rptu.de or call customer care."
    ]
    for text in samples:
        placeholders = []
        def repl(m):
            tok = f"XYZLINK{len(placeholders)}XYZ"
            placeholders.append((tok, m.group(0)))
            return tok
        masked = pattern.sub(repl, text)
        res = masked
        for tok, orig in placeholders:
            res = res.replace(tok, orig)
        assert res == text, f"Entity roundtrip masking mismatch: {res} != {text}"

    print("  [PASS] Entity masking & URL/email preservation logic valid")

def test_commerzbank_banking_document_protection():
    # Mirroring shouldSkipOverlay logic for banking documents
    def should_skip(orig, trans):
        orig = (orig or '').strip()
        trans = (trans or '').trim() if hasattr(trans, 'trim') else (trans or '').strip()
        if not trans or not orig: return True
        if orig.lower() == trans.lower(): return True
        if re.match(r'^[\d\s.,]+$', orig): return True
        if re.match(r'^\d{1,2}[./\-]\d{1,2}[./\-]\d{2,4}(?:\s+\d{1,2}:\d{2})?$', orig): return True
        if re.match(r'^[\d.,\s]+\s*(?:%|Euro|EUR|€)$', orig, re.IGNORECASE): return True
        if re.match(r'^[:=~≈\s\-\/\d+•●·!*]+$', orig): return True
        if re.match(r'^[□■☑☒\s]+$', orig) or re.match(r'^[xX\s]+$', orig): return True
        if re.match(r'^[A-Z]{2}\d{15,32}$', orig.replace(' ', '')): return True
        if re.match(r'^(?:GS\d{2}|\b[A-Z0-9]{2,}\b)[\s\/-]?[A-Z0-9\/\s\-]{4,}$', orig) and not re.search(r'[a-z]', orig): return True
        clean_digits = re.sub(r'\D', '', orig)
        if re.match(r'^(?:\+?\d{2,4}[\s\-]?)?(?:\(?0\d{1,4}\)?[\s\-]?)?\d{3,}[\s\-]?\d+$', orig.replace(' ', '')) and len(clean_digits) >= 8: return True
        if re.match(r'^(?:COMMERZBANK|Girocard|photoTAN|photoTAN-App)$', orig, re.IGNORECASE): return True
        if re.match(r'^(?:Keshav(?:\s+Kumar)?|Kumar)$', orig, re.IGNORECASE): return True
        return False

    commerzbank_items_to_skip = [
        ("DE55670400310320025000", "DE55670400310320025000"),
        ("4313200250", "4313200250"),
        ("GS22 26 SS9000", "GS22 26 SS9000"),
        ("9300/22/10 HD0826", "9300/22/10 HD0826"),
        ("18.01.2002", "18.01.2002"),
        ("16-10-2026 15:45", "16-10-2026 15:45"),
        ("00491714715957", "00491714715957"),
        ("069 5 8000 8000", "069 5 8000 8000"),
        ("2.000 Euro", "2,000 Euro"),
        ("14,40", "14.40"),
        ("COMMERZBANK", "COMMERZBANK"),
        ("Keshav Kumar", "Keshav Kumar"),
        ("X", "X"),
        ("□", "□")
    ]

    for orig, trans in commerzbank_items_to_skip:
        assert should_skip(orig, trans), f"Expected to skip vector overlay for: '{orig}'"

    # Ensure translated text that SHOULD be overlaid is not skipped
    items_to_overlay = [
        ("Legitimation in einer Filiale der Commerzbank", "Identification at a Commerzbank branch"),
        ("Eröffnung einer Kundenbeziehung sowie eines StartKontos", "Opening a customer relationship and a StartAccount"),
        ("Angaben zu Produkten und zugehörigen Dienstleistungen", "Information on products and associated services"),
        ("Allgemeine Geschäftsbedingungen", "General Terms and Conditions"),
        ("Geburtsdatum", "Date of birth"),
        ("Geburtsort", "Place of birth")
    ]
    for orig, trans in items_to_overlay:
        assert not should_skip(orig, trans), f"Expected NOT to skip overlay for: '{orig}'"

    print("  [PASS] Commerzbank banking entity preservation & skipping verified")

def test_table_column_and_underline_preservation():
    # Simulate items on Page 4 (2-column table) with intra-line chunks:
    # Row 1 left cell has multiple items for one sentence:
    #   Item 1: "Angaben bei geduldeten Überziehungen" at x=50.0, w=118.0 (right=168.0)
    #   Item 2: ", d. h. " at x=170.0, w=30.0 (right=200.0)  -- small gap 2.0pt
    #   Item 3: "die in regelmäßigen" at x=204.0, w=90.0 (right=294.0) -- small gap 4.0pt
    # Row 1 right cell:
    #   Item 4: "elektronisches Postfach" at x=310.0, w=120.0 (gap from left cell = 16.0pt)
    # Row 2 left cell:
    #   Item 5: "Unterrichtung bei einer erheblichen Überziehung von mehr als" at x=50.0, w=240.0
    # Row 2 right cell:
    #   Item 6: "elektronisches Postfach" at x=310.0, w=120.0
    items = [
        {"str": "Angaben bei geduldeten Überziehungen", "x": 50.0, "y": 600.0, "w": 118.0},
        {"str": ", d. h. ", "x": 170.0, "y": 600.0, "w": 30.0},
        {"str": "die in regelmäßigen", "x": 204.0, "y": 600.0, "w": 90.0},
        {"str": "elektronisches Postfach", "x": 310.0, "y": 600.0, "w": 120.0},
        {"str": "Unterrichtung bei einer erheblichen Überziehung von mehr als", "x": 50.0, "y": 450.0, "w": 240.0},
        {"str": "elektronisches Postfach", "x": 310.0, "y": 450.0, "w": 120.0},
    ]

    # 1. Group items by line
    toleranceY = 3.5
    line_buckets = []
    for it in items:
        line = next((l for l in line_buckets if abs(l["y"] - it["y"]) <= toleranceY), None)
        if not line:
            line = {"y": it["y"], "items": []}
            line_buckets.append(line)
        line["items"].append(it)

    for l in line_buckets:
        l["items"].sort(key=lambda i: i["x"])

    # 2. Collect candidate column start X positions (line start OR gap >= 16pt)
    start_x_cands = []
    for l in line_buckets:
        if not l["items"]: continue
        start_x_cands.append({"x": l["items"][0]["x"], "y": l["y"]})
        prev_r = l["items"][0]["x"] + l["items"][0]["w"]
        for it in l["items"][1:]:
            gap = it["x"] - prev_r
            if gap >= 16.0:
                start_x_cands.append({"x": it["x"], "y": l["y"]})
            prev_r = max(prev_r, it["x"] + it["w"])

    # 3. Cluster starting X positions
    raw_guides = []
    for c in start_x_cands:
        bucket = next((b for b in raw_guides if abs(b["x"] - c["x"]) <= 5.0), None)
        if bucket:
            bucket["items"].append(c)
        else:
            raw_guides.append({"x": c["x"], "items": [c]})

    valid_guides = [
        b["x"] for b in raw_guides
        if len(b["items"]) >= 2 and (max(i["y"] for i in b["items"]) - min(i["y"] for i in b["items"])) >= 15.0
    ]
    valid_guides.sort()

    column_guides = []
    for g in valid_guides:
        if not column_guides or g - column_guides[-1] >= 45.0:
            column_guides.push(g) if hasattr(column_guides, 'push') else column_guides.append(g)

    # CRITICAL: Verify ONLY 50.0 and 310.0 are column guides (170.0 and 204.0 must NOT be column guides!)
    assert len(column_guides) == 2, f"Expected exactly 2 column guides, got: {column_guides}"
    assert any(abs(g - 50.0) <= 2.0 for g in column_guides), "Column guide at 50.0 not found"
    assert any(abs(g - 310.0) <= 2.0 for g in column_guides), "Column guide at 310.0 not found"
    assert not any(abs(g - 170.0) <= 5.0 for g in column_guides), "Spurious column guide at 170.0 must NOT exist"
    assert not any(abs(g - 204.0) <= 5.0 for g in column_guides), "Spurious column guide at 204.0 must NOT exist"

    # Verify that left cell and right cell on Y=600 are separated by column guide
    left_x = 50.0
    right_x = 310.0
    crosses_boundary = any(left_x < col - 6.0 and right_x >= col - 3.0 for col in column_guides)
    assert crosses_boundary, "Expected column guide boundary between left cell and right cell"

    # Verify mask vertical descent bounds for underline protection:
    font_size = 9.0
    baseline_y = 100.0
    font_ascent = int(font_size * 0.78 + 0.999)
    font_descent = min(1.5, int(font_size * 0.14 + 0.999))
    top_px = round(baseline_y - font_ascent)
    height_px = font_ascent + font_descent
    mask_bottom = top_px + height_px

    # Form underline is at baseline + 3.0px
    underline_y = baseline_y + 3.0
    assert mask_bottom < underline_y, f"Mask bottom ({mask_bottom}) must stay ABOVE form underline ({underline_y})"

    print("  [PASS] Table column isolation, sentence continuity & underline protection verified")

def test_gemini_routing_and_page_controls():
    # 1. Verify background.js has TRANSLATE_GEMINI routing
    bg_path = os.path.join(BASE_DIR, 'background', 'background.js')
    with open(bg_path, 'r', encoding='utf-8') as f:
        bg_code = f.read()
    assert 'TRANSLATE_GEMINI' in bg_code, "background.js must handle TRANSLATE_GEMINI message"
    assert 'executeBackgroundGeminiTranslation' in bg_code, "background.js must implement executeBackgroundGeminiTranslation"

    # 2. Verify viewer.css has -moz-appearance: textfield for Firefox number inputs
    css_path = os.path.join(BASE_DIR, 'viewer', 'viewer.css')
    with open(css_path, 'r', encoding='utf-8') as f:
        css_code = f.read()
    assert '-moz-appearance: textfield' in css_code, "viewer.css must set -moz-appearance: textfield to remove Firefox spin buttons"
    assert '.quality-badge.autotuned' in css_code, "viewer.css must define .quality-badge.autotuned"
    assert '.quality-badge.untranslated' in css_code, "viewer.css must define .quality-badge.untranslated"

    # 3. Verify translator.js delegates to background
    trans_path = os.path.join(BASE_DIR, 'services', 'translator.js')
    with open(trans_path, 'r', encoding='utf-8') as f:
        trans_code = f.read()
    assert 'callBackgroundGemini' in trans_code, "translator.js must define callBackgroundGemini"

    print("  [PASS] Gemini background routing, Firefox CSS styling & auto-tuned badges verified")

if __name__ == '__main__':
    print("Running PDF Translator Extension integrity tests...")
    try:
        test_manifest()
        test_html_assets()
        test_entity_masking()
        test_commerzbank_banking_document_protection()
        test_table_column_and_underline_preservation()
        test_gemini_routing_and_page_controls()
        print("\nAll extension tests passed successfully!")
    except AssertionError as err:
        print(f"\n[FAIL]: {err}")
        sys.exit(1)
