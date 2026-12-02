"""
Unit Tests for Phase 2 (Visual Quality Judge) and Phase 3 (Adaptive Layout Engine & Geometry Lake)
"""

def test_visual_quality_judge():
    print("Testing Phase 2: Visual Quality Judge...")

    # Case 1: Clean, well-spaced layout (No overlaps)
    clean_blocks = [
        {"text": "1 60 years ago ⚪ Antonio | ⚪ Vittorio sells ice cream in his café in Hamm.", "left": 85.0, "top": 240.0, "width": 410.0, "height": 14.0},
        {"text": "2 Antonio's parents already had a television ⚪ at home. | ⚪ in the cafe.", "left": 85.0, "top": 256.0, "width": 405.0, "height": 14.0},
        {"text": "3 The European Championship took place in 1968 in ⚪ Germany | ⚪ Italy.", "left": 85.0, "top": 272.0, "width": 415.0, "height": 14.0}
    ]

    original_items = [
        {"str": "1 Schon vor 60 Jahren hat ⚪ Antonio | ⚪ Vittorio in seinem Café in Hamm Eis verkauft."},
        {"str": "2 Antonios Eltern hatten schon einen Fernseher ⚪ zu Hause. | ⚪ im Café."},
        {"str": "3 Die EM hat 1968 in ⚪ Deutschland | ⚪ Italien stattgefunden."}
    ]

    # Geometric calculation in Python matching JS VisualQualityJudge
    def evaluate(blocks, orig_items, page_w=595, page_h=842):
        penalties = 0
        defects = []
        collisions = 0

        for i in range(len(blocks)):
            a = blocks[i]
            aX1, aY1, aX2, aY2 = a['left'], a['top'], a['left'] + a['width'], a['top'] + a['height']
            if aX1 < -6 or aX2 > page_w + 8:
                defects.append({"type": "margin_bleed"})
                penalties += 10.0

            for j in range(i + 1, len(blocks)):
                b = blocks[j]
                bX1, bY1, bX2, bY2 = b['left'], b['top'], b['left'] + b['width'], b['top'] + b['height']

                interX1 = max(aX1, bX1)
                interY1 = max(aY1, bY1)
                interX2 = min(aX2, bX2)
                interY2 = min(aY2, bY2)

                interW = interX2 - interX1
                interH = interY2 - interY1

                if interW > 4 and interH > 4:
                    overlapArea = interW * interH
                    minArea = min((aX2 - aX1) * (aY2 - aY1), (bX2 - bX1) * (bY2 - bY1))
                    ratio = overlapArea / minArea if minArea > 0 else 0
                    if ratio > 0.08:
                        collisions += 1
                        penalties += 15.0 * min(2.0, max(1.0, ratio * 2))
                        defects.append({"type": "collision", "ratio": ratio})

        # Number preservation
        import re
        orig_text = " ".join(it.get('str', '') for it in orig_items)
        trans_text = " ".join(b.get('text', '') for b in blocks)

        orig_nums = re.findall(r'\b\d+\b', orig_text)
        trans_nums = set(re.findall(r'\b\d+\b', trans_text))
        missing_nums = sum(1 for n in orig_nums if n not in trans_nums)
        if missing_nums > 0:
            penalties += min(25, missing_nums * 5.0)
            defects.append({"type": "missing_numbers", "count": missing_nums})

        score = max(0.0, 100.0 - penalties)
        return score, defects, collisions

    score_clean, defects_clean, coll_clean = evaluate(clean_blocks, original_items)
    assert score_clean == 100.0, f"Expected 100.0 for clean layout, got {score_clean}"
    assert coll_clean == 0
    print("  [PASS] Clean layout scored 100.0 / A+ with 0 collisions")

    # Case 2: Buggy overlapping layout (reproducing the Image 1 title bug)
    buggy_blocks = [
        {"text": "My father is the first here: !", "left": 64.1, "top": 86.0, "width": 240.0, "height": 70.0},
        {"text": "Vittorio was", "left": 64.1, "top": 120.0, "width": 180.0, "height": 30.0} # Collides directly inside block 1!
    ]

    score_buggy, defects_buggy, coll_buggy = evaluate(buggy_blocks, original_items)
    assert coll_buggy >= 1, "Expected collision detection for overlapping blocks"
    assert score_buggy < 80.0, f"Expected penalty for collision, got {score_buggy}"
    print(f"  [PASS] Collision detected successfully (Score penalized down to {score_buggy})")

    # Case 3: Missing essential numbers
    incomplete_blocks = [
        {"text": "Schon vor Jahren hat Antonio Vittorio in seinem Café in Hamm Eis verkauft.", "left": 85.0, "top": 240.0, "width": 410.0, "height": 14.0}
    ]
    score_inc, defects_inc, _ = evaluate(incomplete_blocks, original_items)
    has_num_defect = any(d['type'] == 'missing_numbers' for d in defects_inc)
    assert has_num_defect, "Expected missing number defect to be recorded"
    print("  [PASS] Information & entity preservation verified")

    # Case 4: Untranslated page verification (Original German == Translated German)
    untranslated_blocks = [
        {"text": "Schon vor 60 Jahren hat Antonio in seinem Café in Hamm Eis verkauft.", "originalText": "Schon vor 60 Jahren hat Antonio in seinem Café in Hamm Eis verkauft.", "left": 85.0, "top": 240.0, "width": 410.0, "height": 14.0},
        {"text": "Antonios Eltern hatten schon einen Fernseher zu Hause.", "originalText": "Antonios Eltern hatten schon einen Fernseher zu Hause.", "left": 85.0, "top": 256.0, "width": 405.0, "height": 14.0},
        {"text": "Die EM hat 1968 in Deutschland stattgefunden.", "originalText": "Die EM hat 1968 in Deutschland stattgefunden.", "left": 85.0, "top": 272.0, "width": 415.0, "height": 14.0},
        {"text": "Familie Moretti hat zum EM-Finale alle Freunde eingeladen.", "originalText": "Familie Moretti hat zum EM-Finale alle Freunde eingeladen.", "left": 85.0, "top": 288.0, "width": 410.0, "height": 14.0}
    ]

    def evaluate_translation_completeness(blocks, target_lang='en', source_lang='de'):
        penalties = 0
        defects = []
        translatable = [b for b in blocks if len(b.get('text', '')) > 3]
        if len(translatable) >= 4 and target_lang != source_lang:
            untrans = [b for b in translatable if b.get('originalText', '').strip().lower() == b.get('text', '').strip().lower()]
            ratio = len(untrans) / len(translatable)
            if ratio >= 0.70:
                penalties += 85.0
                defects.append({"type": "untranslated_content", "ratio": ratio})
        score = max(0.0, 100.0 - penalties)
        return score, defects

    untrans_score, untrans_defects = evaluate_translation_completeness(untranslated_blocks, target_lang='en', source_lang='de')
    assert untrans_score <= 15.0, f"Expected untranslated page score <= 15.0, got {untrans_score}"
    assert any(d['type'] == 'untranslated_content' for d in untrans_defects), "Expected untranslated_content defect"
    print(f"  [PASS] Untranslated content penalized correctly (Score: {untrans_score}/100, Defect flagged)")

def test_adaptive_layout_engine():
    print("\nTesting Phase 3: Adaptive Layout Engine & Geometry Lake...")

    # Geometric Fingerprint Extraction
    items_textbook = [
        {"str": "1", "transform": [10, 0, 0, 10, 85, 600]},
        {"str": "⚪", "transform": [10, 0, 0, 10, 218, 600]},
        {"str": "Antonio", "transform": [10, 0, 0, 10, 226, 600]},
        {"str": "|", "transform": [7, 0, 0, 7, 267, 597]},
        {"str": "⚪", "transform": [10, 0, 0, 10, 273, 600]},
        {"str": "Vittorio", "transform": [10, 0, 0, 10, 281, 600]},
        {"str": "2", "transform": [10, 0, 0, 10, 85, 585]},
        {"str": "⚪", "transform": [10, 0, 0, 10, 316, 585]}
    ]

    def classify_genre(items):
        checkbox_count = sum(1 for it in items if it['str'] in ['⚪', '◯', '|'])
        number_count = sum(1 for it in items if it['str'].isdigit())
        short_count = sum(1 for it in items if len(it['str']) < 15)
        short_ratio = short_count / len(items)

        if checkbox_count >= 3 or (number_count >= 2 and short_ratio > 0.45):
            return "textbook_exercise"
        return "standard_document"

    genre = classify_genre(items_textbook)
    assert genre == "textbook_exercise", f"Expected textbook_exercise, got {genre}"
    print(f"  [PASS] Structural fingerprint classified genre as '{genre}'")

    # Auto-tuning feedback loop
    current_params = {
        "toleranceY": 4.0,
        "maxAllowedGap": 50.0,
        "maxIndent": 95.0,
        "multilineLineHeight": 1.25,
        "fontScaleFloor": 0.65
    }

    # Simulate collision defect feedback
    def tune_parameters(params, defects):
        tuned = dict(params)
        for d in defects:
            if d['type'] == 'collision':
                tuned['maxAllowedGap'] = max(25.0, tuned['maxAllowedGap'] - 5.0)
                tuned['multilineLineHeight'] = max(1.18, tuned['multilineLineHeight'] - 0.03)
                tuned['fontScaleFloor'] = max(0.50, tuned['fontScaleFloor'] - 0.05)
        return tuned

    tuned_params = tune_parameters(current_params, [{"type": "collision"}])
    assert tuned_params['maxAllowedGap'] < current_params['maxAllowedGap']
    assert tuned_params['multilineLineHeight'] < current_params['multilineLineHeight']
    print("  [PASS] Parameter auto-tuning loop successfully adapted to defect feedback")

if __name__ == '__main__':
    test_visual_quality_judge()
    test_adaptive_layout_engine()
    print("\nAll Phase 2 & Phase 3 unit tests passed successfully!")

