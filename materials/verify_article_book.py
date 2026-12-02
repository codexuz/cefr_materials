"""Verify the B2 article book: structure, content, glossary and palette."""
import os
import re
import sys

import pymupdf

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import build_article_book as A  # noqa: E402

BOOK = os.path.join(A.ROOT, A.OUT_NAME)

fails, notes = [], []


def check(ok, msg):
    (notes if ok else fails).append(("PASS" if ok else "FAIL") + "  " + msg)


def tight(s):
    return re.sub(r"\s+", "", s).lower()


def hexcol(rgb):
    return "#%02X%02X%02X" % tuple(round(c * 255) for c in rgb[:3])


def main():
    arts = A.load_articles(A.DEFAULT_COUNT)
    doc = pymupdf.open(BOOK)
    toc = doc.get_toc()
    n = len(arts)

    per = A.PAGES_PER_ARTICLE
    tk = A.load_toolkit()
    pm, page_of_type, key_start, key_count = A.layout(arts, tk)
    check(n == A.DEFAULT_COUNT, f"{n} articles loaded")
    check(doc.page_count == 2 + A.TOOLKIT_PAGES + per * n + key_count + 1,
          f"{doc.page_count} pages = cover + contents + {A.TOOLKIT_PAGES} toolkit + {n} x {per} "
          f"+ {key_count} answer key + back cover")
    check(len(toc) == 2 + 4 + len(tk["order"]) + 5 * n + 2, f"bookmarks: {len(toc)}")
    check({(round(p.rect.width), round(p.rect.height)) for p in doc} == {(595, 842)}, "every page is A4")

    openers = [e[2] for e in toc if e[0] == 1 and re.match(r"\d\d ", e[1])]
    check(openers == pm, f"articles open every {per} pages from page {pm[0]}")

    # --- exercise pages after every article -------------------------------
    exercises, _ = A.load_exercises(arts)
    missing, unshuffled, overflow = [], [], []
    for i, p in enumerate(openers, 1):
        ex = exercises[i]
        tr, sh, ide = (doc[p + k] for k in (1, 2, 4))      # 0-based: opener is p - 1
        tr_t, sh_t, id_t = (tight(pg.get_text()) for pg in (tr, sh, ide))
        if "translation" not in tr_t or "shuffledsentences" not in sh_t or "planyourparagraphs" not in id_t:
            missing.append(f"{i}:labels")
        for j, (uz, en, ru) in enumerate(ex["sentences"], 1):
            if tight(uz) not in tr_t:
                missing.append(f"{i}:uz{j}")
            if tight(f"({ru})") not in tr_t:
                missing.append(f"{i}:ru{j}")
            mixed = A.shuffled(en, f"{i}-{j}")
            if tight("/".join(mixed)) not in sh_t:
                missing.append(f"{i}:mix{j}")
            if mixed == [c.strip() for c in en.split(" / ")]:
                unshuffled.append(f"{i}:{j}")
        for en, uz in ex["vocabulary"]:
            if tight(en) not in sh_t or tight(uz) not in sh_t:
                missing.append(f"{i}:vocab {en}")
        for idea in ex["ideas"]:
            for part in ("title", "main", "think", "explain"):
                if tight(idea[part]) not in id_t:
                    missing.append(f"{i}:idea {idea['title'][:20]}")
        # nothing runs past the text box (it ends at 792pt, above the folio)
        for pg in (tr, sh, ide, doc[p + 3], doc[p + 5]):
            if any(b[3] > 793 and b[1] < 800 for b in pg.get_text("blocks")):
                overflow.append(i)
    check(not missing, f"every sentence (Uzbek, Russian, shuffled), vocabulary pair and idea printed ({len(missing)} missing)"
          + ("" if not missing else f": {missing[:5]}"))
    check(not unshuffled, f"every shuffled sentence is out of order ({len(unshuffled)} in order)")
    check(not overflow, f"exercise pages keep inside their text box ({len(overflow)} overflowing)")

    # --- essay course: types, writing skills, the essay itself ----------------
    from collections import Counter
    types = Counter(exercises[i]["essay_type"] for i in exercises)
    check(set(types) == set(tk["order"]) and min(types.values()) >= 3,
          f"every essay type used at least 3 times ({dict(types)})")
    check({exercises[i]["essay_type"] for i in range(1, 6)} == set(tk["order"]),
          "articles 1–5 cover all five types, with the full template")
    skills, writing = [], []
    for i, p in enumerate(openers, 1):
        ex = exercises[i]
        pr_t, wr_t = tight(doc[p + 3].get_text()), tight(doc[p + 5].get_text())
        for q, s in ex["paraphrase"]["hints"]:
            if tight(q) not in pr_t or tight(s) not in pr_t:
                skills.append(f"{i}:hint {q[:20]}")
        gaps = re.split(r"\{\d\}", ex["linkers"]["text"])
        if any(tight(g) not in pr_t for g in gaps if g.strip()):
            skills.append(f"{i}:linker text")
        if any(tight(w) not in pr_t for w in ex["linkers"]["answers"] + ex["linkers"]["distractors"]):
            skills.append(f"{i}:linker box")
        if tight(ex["essay"]) not in pr_t:
            skills.append(f"{i}:question")
        kind = ex["essay_type"]
        num, stage = A.stage_for(i, tk)
        for want in (ex["essay"], tk["types"][kind]["name"], f"p. {page_of_type[kind]}",
                     f"Stage {num} of 4", stage["name"], "Check your essay"):
            if tight(want) not in wr_t:
                writing.append(f"{i}:{want[:24]}")
    check(not skills, f"paraphrase hints, question and linker gap-fill printed for every article ({len(skills)} missing)"
          + ("" if not skills else f": {skills[:4]}"))
    check(not writing, f"every essay page shows its type, template page, stage and checklist ({len(writing)} missing)"
          + ("" if not writing else f": {writing[:4]}"))

    # --- the toolkit -----------------------------------------------------------
    tk_text = tight(" ".join(doc[i].get_text() for i in range(A.TOOLKIT_START - 1, A.TOOLKIT_START - 1 + A.TOOLKIT_PAGES)))
    tk_missing, short = [], []
    for kind in tk["order"]:
        t = tk["types"][kind]
        tpl, smp = tight(doc[page_of_type[kind] - 1].get_text()), tight(doc[page_of_type[kind]].get_text())
        if tight(t["name"]) not in tpl or tight(t["frame"][2][1].split("[")[0]) not in tpl:
            tk_missing.append(f"{kind}:template")
        s = t["sample"]
        if tight(s["intro"]) not in smp or tight(s["conclusion"]) not in smp:
            tk_missing.append(f"{kind}:sample")
        words = len(" ".join([s["intro"], s["conclusion"]] + [x for p in s["body"] for _, x in p]).split())
        if words < 250:
            short.append(f"{t['name']} {words}")
    for title, rows in tk["phrases"]:
        if any(tight(p) not in tk_text for p, _ in rows):
            tk_missing.append(f"phrases:{title}")
    check(not tk_missing, f"toolkit prints every template, model essay and phrase group ({len(tk_missing)} missing)"
          + ("" if not tk_missing else f": {tk_missing[:4]}"))
    if short:
        notes.append(f"NOTE  model essays under 250 words: {', '.join(short)}")

    # --- answer key ------------------------------------------------------------
    key_text = tight(" ".join(doc[i].get_text() for i in range(key_start - 1, key_start - 1 + key_count)))
    key_missing = []
    for i in range(1, n + 1):
        ex = exercises[i]
        wants = ex["key_translation"] + [A.sentence_case(en) for _, en, _ in ex["sentences"]] + \
                [ex["paraphrase"]["model"], ex["paraphrase"]["thesis"]]
        if any(tight(w) not in key_text for w in wants):
            key_missing.append(f"{i}:text")
        order = "".join(f"{j}{a}" for j, a in enumerate(ex["linkers"]["answers"], 1))
        if tight(order) not in key_text.replace("·", ""):     # printed as "1 However · 2 …"
            key_missing.append(f"{i}:linkers")
    quiz = [tk["types"][exercises[a]["essay_type"]]["name"] for a in tk["quiz_articles"]]
    if tight("".join(f"{j}{q}" for j, q in enumerate(quiz, 1))) not in key_text.replace("·", ""):
        key_missing.append("quiz")
    check(not key_missing, f"answer key complete: translations, sentences, paraphrase, linkers, quiz "
          f"({len(key_missing)} missing)" + ("" if not key_missing else f": {key_missing[:4]}"))

    # --- the book names the centre, and no exam ------------------------------
    # the Telegram handle is the channel's address, not wording, so leave it out
    all_raw = re.sub(re.escape(A.TELEGRAM), "", " ".join(pg.get_text() for pg in doc), flags=re.I)
    exam_words = sorted({w for w in ("CEFR", "Multilevel")
                         if re.search(rf"{w}", all_raw, re.I)})
    check(not exam_words, f"no CEFR or Multilevel wording ({exam_words or 'none'})")
    centre = tight(A.BOOK_TITLE)
    check(centre in tight(doc[0].get_text()) and centre in tight(doc[-1].get_text()),
          f"{A.BOOK_TITLE} named on cover and back")

    # --- Telegram QR on the cover and the back -------------------------------
    try:
        import zxingcpp
        from PIL import Image
        found = []
        for idx in (0, doc.page_count - 1):
            pix = doc[idx].get_pixmap(matrix=pymupdf.Matrix(3, 3))
            img = Image.frombytes("RGB", (pix.width, pix.height), pix.samples)
            found.append([r.text for r in zxingcpp.read_barcodes(img)])
        check(all(A.TELEGRAM_URL in f for f in found),
              f"Telegram QR decodes to {A.TELEGRAM_URL} on cover and back ({found})")
    except ImportError:
        notes.append("SKIP  QR decode (pip install zxing-cpp to check it)")
    handle = f"@{A.TELEGRAM}".lower()      # the cover sets it in capitals
    check(handle in doc[0].get_text().lower() and handle in doc[-1].get_text().lower(),
          f"@{A.TELEGRAM} printed on cover and back")

    bad_kick, no_photo, no_gloss, bad_terms, bad_text, other_level, strays = [], [], [], [], [], [], []
    for i, (art, p) in enumerate(zip(arts, openers), 1):
        op, rd = doc[p - 1], doc[p]
        if f"article{i:02d}" not in tight(op.get_text()):
            bad_kick.append(i)
        if not any(b["width"] > 300 and b["height"] > 200 for b in op.get_image_info()):
            no_photo.append(i)

        text = tight(rd.get_text())
        if "glossary" not in text:
            no_gloss.append(i)
        for term in A.vocab(art):
            if tight(term) not in text:
                bad_terms.append(f"{i}:{term}")
        body = A.plain(A.passage(art))
        for sample in (body[120:190], body[len(body) // 2: len(body) // 2 + 70], body[-80:-10]):
            if tight(re.sub(r"\s+([.,;:!?])", r"\1", sample)) not in text:
                bad_text.append(i)
                break
        # only the B2 version: an opening run of the B1 text must not appear
        b1 = A.plain(art["mock_data"].get("passageB1") or "")
        if b1 and tight(b1[20:90]) in text and b1[20:90] not in body:
            other_level.append(i)

        # text stays in its column: body 42..360, glossary panel 378..553
        for b in rd.get_text("blocks"):
            if b[1] < 70 or b[3] > 800:
                continue
            if not (b[2] <= 361.5 or b[0] >= 377.0):
                strays.append((i, round(b[0]), round(b[2])))

    check(not bad_kick, f"every opener carries its kicker ({len(bad_kick)} missing)")
    check(not no_photo, f"every opener carries its photograph ({len(no_photo)} missing)")
    check(not no_gloss, f"every reading page has its glossary ({len(no_gloss)} missing)")
    check(not bad_terms, f"every glossary term printed ({len(bad_terms)} missing)"
          + ("" if not bad_terms else f": {bad_terms[:5]}"))
    check(not bad_text, f"every B2 passage printed in full ({len(bad_text)} incomplete)")
    check(not other_level, f"only the B2 version is used ({len(other_level)} with B1 text)")
    check(not strays, f"body text and glossary keep to their columns ({len(strays)} strays)"
          + ("" if not strays else f": {strays[:4]}"))

    # palette: every vector fill is a neutral, or a tint or shade of dodgerblue
    # or one of the three accents. Compared by hue, so tints pass but a new
    # colour does not.
    import colorsys

    def hue(hex_):
        h = hex_.lstrip("#")
        return colorsys.rgb_to_hsv(*(int(h[i:i + 2], 16) / 255 for i in (0, 2, 4)))

    hues = [hue(c)[0] * 360 for c in [A.BLUE] + [a for a, _ in A.ACCENTS]]
    seen = set()
    for p in doc:
        for g in p.get_drawings():
            for key in ("fill", "color"):
                c = g.get(key)
                if c:
                    seen.add(hexcol(c))
    off = []
    for c in sorted(seen):
        h, s, v = hue(c)
        if s < 0.13:                       # greys, ink, paper, white
            continue
        if min(min(abs(h * 360 - x), 360 - abs(h * 360 - x)) for x in hues) > 8:
            off.append(c)
    check(not off, f"palette limited to dodgerblue + accents and their tints ({len(off)} other colours)"
          + ("" if not off else f": {off[:8]}"))

    print("\n".join(notes))
    print()
    if fails:
        print("\n".join(fails))
        print(f"\n{len(fails)} CHECK(S) FAILED")
        return 1
    print(f"ALL {len(notes)} CHECKS PASSED")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
