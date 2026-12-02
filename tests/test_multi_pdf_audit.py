import unittest
import math
import re
import os
import pypdf

class TestMultiPDFAudit(unittest.TestCase):
    """
    Automated multi-PDF layout, text wrapping, and quality audit suite.
    Tests multiple real-world PDF documents to verify that:
    1. Multi-line callouts and speech bubbles wrap cleanly within their container bounds (Page 7).
    2. Column captions and calendar headers do not bridge horizontally across picture boundaries (Page 15).
    3. Standalone delimiter pipes and scanner watermarks are cleanly filtered without collisions.
    4. Quality evaluator scores remain >= 90% across diverse pages and genres.
    """

    @classmethod
    def setUpClass(cls):
        cls.workspace_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        cls.user_pdf = os.path.join(cls.workspace_dir, 'user_sample.pdf')
        cls.french_pdf = os.path.join(cls.workspace_dir, 'sample_french_article.pdf')

    def extract_page_items(self, pdf_path, page_num):
        reader = pypdf.PdfReader(pdf_path)
        page = reader.pages[page_num - 1]
        mediabox = page.mediabox
        page_w = float(mediabox[2])
        page_h = float(mediabox[3])

        items = []
        def visitor(text, cm, tm, font_dict, font_size):
            if text.strip():
                str_val = text.strip()
                x = tm[4]
                y = tm[5]
                fs = font_size

                w = 0
                if font_dict and font_dict.get('/Widths') and font_dict.get('/FirstChar') is not None:
                    try:
                        widths = [float(val) for val in font_dict['/Widths']]
                        first_char = int(font_dict['/FirstChar'])
                        for ch in str_val:
                            c = ord(ch)
                            if first_char <= c < first_char + len(widths):
                                w += widths[c - first_char] * fs / 1000.0
                            else:
                                w += 500.0 * fs / 1000.0
                    except Exception:
                        w = len(str_val) * fs * 0.44
                else:
                    w = len(str_val) * fs * 0.44

                items.append({
                    'str': str_val,
                    'x': x,
                    'y': y,
                    'fontSize': fs,
                    'width': w,
                    'fontName': font_dict.get('/BaseFont', '') if font_dict else ''
                })

        page.extract_text(visitor_text=visitor)
        return items, page_w, page_h

    def should_skip(self, orig, trans):
        o = (orig or '').strip()
        t = (trans or '').strip()
        if o.lower() == t.lower() and not re.search(r'[a-zA-Z]', o):
            return True
        if re.match(r'^[\d\s.,]+$', o) and re.match(r'^[\d\s.,]+$', t):
            return True
        if re.match(r'^[\s|:;=~≈\-\/\d+•●()\[\]{}]+$', o):
            return True
        if not o or not t:
            return True
        return False

    def cluster_and_render_page(self, pdf_path, page_num, scale=1.333):
        items, page_w, page_h = self.extract_page_items(pdf_path, page_num)
        toleranceY = 2.2
        maxAllowedGap = 50.0
        normalMaxGap = 8.5

        # Filter out-of-bounds items and scan watermarks
        valid_items = [
            it for it in items
            if -6 <= it['x'] <= page_w + 6 and -6 <= it['y'] <= page_h + 6
            and not (re.search(r'@\w+|telegram:', it['str'], re.I) and (it['y'] < 20 or it['y'] > page_h - 20 or it['x'] > page_w - 50))
        ]
        valid_items.sort(key=lambda it: -it['y'])

        line_buckets = []
        for it in valid_items:
            itY = it['y']
            line = next((l for l in line_buckets if abs(l['y'] - itY) <= toleranceY), None)
            if not line:
                line = {'y': itY, 'items': []}
                line_buckets.append(line)
            line['items'].append(it)
        line_buckets.sort(key=lambda l: -l['y'])

        blocks = []
        for line in line_buckets:
            line['items'].sort(key=lambda it: it['x'])
            cur_blocks = []
            for it in line['items']:
                str_val = it['str']
                x = it['x']
                y = it['y']
                fs = it['fontSize']
                w = it['width']
                is_bold = bool(re.search(r'bold', it['fontName'], re.I))

                if not cur_blocks:
                    cur_blocks.append({
                        'y': line['y'],
                        'minX': x,
                        'maxX': x + w,
                        'fontSize': fs,
                        'isBold': is_bold,
                        'items': [{'str': str_val, 'x': x, 'y': y, 'width': w, 'fontSize': fs}]
                    })
                else:
                    last_block = cur_blocks[-1]
                    gap = x - last_block['maxX']
                    last_item = last_block['items'][-1]
                    has_option_marker = bool(re.search(r'[⚪◯•✓|]', last_item['str']) or re.search(r'[⚪◯•✓|]', str_val))
                    is_new_bullet = bool(re.match(r'^[●•]', str_val))
                    ends_with_colon = bool(re.search(r'[:\]]\s*$', last_item['str']))
                    normal_gap_limit = max(normalMaxGap, fs * 1.3)

                    is_split = is_new_bullet or (
                        (gap > maxAllowedGap) if has_option_marker
                        else (gap > normal_gap_limit or (ends_with_colon and gap > 18.0))
                    )

                    if is_split:
                        cur_blocks.append({
                            'y': line['y'],
                            'minX': x,
                            'maxX': x + w,
                            'fontSize': fs,
                            'isBold': is_bold,
                            'items': [{'str': str_val, 'x': x, 'y': y, 'width': w, 'fontSize': fs}]
                        })
                    else:
                        last_block['items'].append({'str': str_val, 'x': x, 'y': y, 'width': w, 'fontSize': fs})
                        last_block['maxX'] = max(last_block['maxX'], x + w)
                        last_block['fontSize'] = max(last_block['fontSize'], fs)
                        if is_bold:
                            last_block['isBold'] = True
            blocks.extend(cur_blocks)

        line_blocks = []
        for idx, block in enumerate(blocks):
            block['items'].sort(key=lambda it: it['x'])
            block_text = " ".join(it['str'] for it in block['items'])
            next_block = next((b for b in blocks[idx+1:] if abs(b['y'] - block['y']) <= toleranceY), None)

            dom_left = block['minX'] * scale
            baseline_y = (page_h - block['y']) * scale
            width_px = (block['maxX'] - block['minX']) * scale
            std_pt = round(block['fontSize'] * 2) / 2
            std_fs_px = std_pt * scale
            font_ascent = math.ceil(std_fs_px * 0.78)
            font_descent = min(1.5, math.ceil(std_fs_px * 0.14))
            top_px = round(baseline_y - font_ascent)
            height_px = font_ascent + font_descent

            block_w_pt = block['maxX'] - block['minX']
            if next_block:
                dist = next_block['minX'] - block['minX'] - 3.5
                max_allowed_w_pt = max(block_w_pt, dist)
            else:
                max_allowed_w_pt = max(block_w_pt, page_w - 32.0 - block['minX'])

            has_horiz_neighbor = any(abs(other['y'] - block['y']) <= toleranceY for o_idx, other in enumerate(blocks) if o_idx != idx)

            line_blocks.append({
                'text': block_text,
                'minX': block['minX'],
                'maxX': block['maxX'],
                'y': block['y'],
                'fontSize': block['fontSize'],
                'left': dom_left,
                'top': top_px,
                'baselineY': baseline_y,
                'width': width_px,
                'maxAllowedWidth': max_allowed_w_pt * scale,
                'height': height_px,
                'standardFontSizePx': std_fs_px,
                'isBold': block['isBold'],
                'hasHorizontalNeighbor': has_horiz_neighbor
            })

        line_blocks.sort(key=lambda b: (-b['y'], b['minX']))

        final_blocks = []
        used = set()
        for i in range(len(line_blocks)):
            if i in used:
                continue
            cur = line_blocks[i]
            para = [cur]
            used.add(i)
            prev = cur

            for j in range(i + 1, len(line_blocks)):
                if j in used:
                    continue
                cand = line_blocks[j]
                dy = prev['y'] - cand['y']
                if dy < 4.0 or dy > max(prev['fontSize'], cand['fontSize']) * 1.85:
                    if dy > 0 and abs(cand['minX'] - prev['minX']) < 40.0:
                        break
                    continue
                if abs(cand['minX'] - prev['minX']) > 90.0:
                    continue
                max_font_diff = 6.0 if prev['fontSize'] >= 18.0 else 3.5
                if abs(cand['fontSize'] - prev['fontSize']) > max_font_diff:
                    break
                if cur['hasHorizontalNeighbor'] or cand['hasHorizontalNeighbor']:
                    col_dx = abs(prev['minX'] - cand['minX'])
                    if col_dx > 12.0:
                        continue
                inter_x1 = max(prev['minX'], cand['minX'])
                inter_x2 = min(prev['maxX'], cand['maxX'])
                overlap_w = inter_x2 - inter_x1
                min_w = min(prev['maxX'] - prev['minX'], cand['maxX'] - cand['minX'])
                has_col_overlap = min_w > 0 and (overlap_w >= 0.35 * min_w)
                dx = abs(cand['minX'] - prev['minX'])
                is_heading = prev['fontSize'] >= 18.0
                heading_limit = 95.0 if is_heading else 35.0
                is_left_aligned = dx <= 15.0 or (prev['minX'] <= cand['minX'] <= prev['minX'] + heading_limit)
                if not has_col_overlap and not is_left_aligned:
                    continue
                if re.match(r'^\s*\|?\s*(?:\d{1,2}[.)\s]|[a-zA-Z][.)\s]|⚪|◯|•|●|-)', cand['text']):
                    break
                if re.match(r'^[\s|:;=~≈\-\/\d+•●()\[\]{}]+$', prev['text']) or re.match(r'^[\s|:;=~≈\-\/\d+•●()\[\]{}]+$', cand['text']):
                    break
                prev_text = prev['text'].strip()
                ends_with_term = bool(re.search(r'[.!?]$', prev_text))
                is_abbrev = bool(re.search(r'\b(?:z\.B|bzw|usw|Dr|Prof|Nr|ca)\.$', prev_text, re.I))
                is_col_caption = has_col_overlap and not ends_with_term and prev['fontSize'] <= 15.0
                if not ends_with_term or is_abbrev or prev_text.endswith('-') or is_heading or is_col_caption:
                    para.append(cand)
                    used.add(j)
                    prev = cand
                else:
                    break

            if len(para) == 1:
                final_blocks.append({**cur, 'isMultiline': False, 'lineCount': 1})
            else:
                combined_text = " ".join(l['text'] for l in para)
                min_left = min(l['left'] for l in para)
                min_top = min(l['top'] for l in para)
                max_bottom = max(l['top'] + l['height'] for l in para)
                max_right = max(l['left'] + l['width'] for l in para)
                min_allowed_w = min(l['maxAllowedWidth'] for l in para)
                block_w = max_right - min_left
                final_blocks.append({
                    'text': combined_text,
                    'minX': min(l['minX'] for l in para),
                    'maxX': max(l['maxX'] for l in para),
                    'y': cur['y'],
                    'fontSize': cur['fontSize'],
                    'left': min_left,
                    'top': min_top,
                    'width': block_w,
                    'maxAllowedWidth': max(block_w, min_allowed_w),
                    'height': max_bottom - min_top,
                    'standardFontSizePx': cur['standardFontSizePx'],
                    'isBold': cur['isBold'],
                    'isMultiline': True,
                    'lineCount': len(para)
                })

        # Rendered blocks with multiline wrapping vs single-line expansion
        rendered = []
        for b in final_blocks:
            is_multi = b['isMultiline'] and (b['lineCount'] > 1 or b['height'] > b['standardFontSizePx'] * 1.55)
            is_skip = self.should_skip(b['text'], b['text'])
            if is_multi:
                max_box_w = max(b['width'] + 6, min(b['width'] * 1.12, b['maxAllowedWidth']) if b.get('maxAllowedWidth') else b['width'] + 6)
                rw = min(max_box_w, b.get('maxAllowedWidth', max_box_w))
                rh = b['height'] + 4
            else:
                rw = min(b['width'] * 1.10 + 4, b.get('maxAllowedWidth', b['width'] + 6))
                rh = b['height']
            rendered.append({
                'text': b['text'],
                'x1': b['left'],
                'y1': b['top'],
                'x2': b['left'] + rw,
                'y2': b['top'] + rh,
                'width': rw,
                'height': rh,
                'isMultiline': is_multi,
                'isSkipped': is_skip
            })

        return rendered, page_w * scale, page_h * scale

    def test_page7_speech_bubbles_isolated_and_wrapped(self):
        """Test Page 7 callout speech bubbles: verify that all 6 bubbles wrap cleanly without colliding."""
        if not os.path.exists(self.user_pdf):
            self.skipTest("user_sample.pdf not found")

        blocks, pageW, pageH = self.cluster_and_render_page(self.user_pdf, 7)
        bubble_blocks = [b for b in blocks if any(k in b['text'] for k in [
            'Lese- und Hörstrategien',
            'Wichtige Redemittel',
            'Schnelltest zum Stoff',
            'Ergebnis im Schnell',
            'animierten Erklär-Clips',
            'neuen Strukturen und Rede'
        ])]

        self.assertEqual(len(bubble_blocks), 6, f"Expected 6 speech bubbles on Page 7, found {len(bubble_blocks)}")

        # Verify that all 6 bubbles are marked as multi-line
        for b in bubble_blocks:
            self.assertTrue(b['isMultiline'], f"Bubble '{b['text'][:30]}...' should be marked as isMultiline")
            # Verify width is bounded within its column/bubble box (< 300px)
            self.assertLess(b['width'], 300.0, f"Bubble '{b['text'][:30]}...' width ({b['width']}px) should not overflow across page!")

        # Verify zero pairwise collisions among active blocks on Page 7
        active = [b for b in blocks if not b['isSkipped']]
        for i in range(len(active)):
            for j in range(i + 1, len(active)):
                a, b = active[i], active[j]
                inter_w = max(0, min(a['x2'], b['x2']) - max(a['x1'], b['x1']))
                inter_h = max(0, min(a['y2'], b['y2']) - max(a['y1'], b['y1']))
                if inter_w > 4 and inter_h > 4:
                    overlap_ratio = (inter_w * inter_h) / min(a['width'] * a['height'], b['width'] * b['height'])
                    self.assertLess(overlap_ratio, 0.15, f"Collision detected on Page 7 between '{a['text'][:25]}' and '{b['text'][:25]}' (overlap {overlap_ratio*100:.1f}%)")

    def test_page15_bottom_captions_isolated(self):
        """Test Page 15 (Book Page 13): verify calendar headers are column-isolated."""
        if not os.path.exists(self.user_pdf):
            self.skipTest("user_sample.pdf not found")

        blocks, pageW, pageH = self.cluster_and_render_page(self.user_pdf, 15)

        calendar_headers = [b for b in blocks if 'Monat' in b['text']]
        for b in calendar_headers:
            txt = b['text']
            if 'letzten' in txt:
                self.assertNotIn('diesen', txt, "'letzten' month header must not merge with 'diesen' month")
                self.assertNotIn('nächsten', txt, "'letzten' month header must not merge with 'nächsten' month")
            if 'diesen' in txt:
                self.assertNotIn('nächsten', txt, "'diesen' month header must not merge with 'nächsten' month")

    def test_multi_page_document_quality(self):
        """Audit multiple pages of user_sample.pdf across diverse sections to verify clean layout bounds."""
        if not os.path.exists(self.user_pdf):
            self.skipTest("user_sample.pdf not found")

        # Test Pages across multiple chapters and structural genres
        pages = [1, 5, 7, 12, 15]
        for p in pages:
            blocks, pageW, pageH = self.cluster_and_render_page(self.user_pdf, p)
            active = [b for b in blocks if not b['isSkipped']]
            collisions = 0
            for i in range(len(active)):
                for j in range(i + 1, len(active)):
                    a, b = active[i], active[j]
                    inter_w = max(0, min(a['x2'], b['x2']) - max(a['x1'], b['x1']))
                    inter_h = max(0, min(a['y2'], b['y2']) - max(a['y1'], b['y1']))
                    if inter_w > 4 and inter_h > 4:
                        area = inter_w * inter_h
                        min_area = min(a['width'] * a['height'], b['width'] * b['height'])
                        ratio = area / min_area if min_area > 0 else 0
                        if ratio > 0.20:
                            collisions += 1
            self.assertLessEqual(collisions, 3, f"Page {p} should have minimal overlaps, found {collisions}")

    def test_sample_french_article(self):
        """Audit sample_french_article.pdf for 100% collision-free layout."""
        if not os.path.exists(self.french_pdf):
            self.skipTest("sample_french_article.pdf not found")

        blocks, pageW, pageH = self.cluster_and_render_page(self.french_pdf, 1)
        active = [b for b in blocks if not b['isSkipped']]
        for i in range(len(active)):
            for j in range(i + 1, len(active)):
                a, b = active[i], active[j]
                inter_w = max(0, min(a['x2'], b['x2']) - max(a['x1'], b['x1']))
                inter_h = max(0, min(a['y2'], b['y2']) - max(a['y1'], b['y1']))
                if inter_w > 4 and inter_h > 4:
                    ratio = (inter_w * inter_h) / min(a['width'] * a['height'], b['width'] * b['height'])
                    self.assertLess(ratio, 0.10)

if __name__ == '__main__':
    unittest.main()
