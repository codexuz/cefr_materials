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
    check(n == A.DEFAULT_COUNT, f"{n} articles loaded")
    check(doc.page_count == 2 + per * n + 1,
          f"{doc.page_count} pages = cover + contents + {n} x {per} + back cover")
    check(len(toc) == 2 + 3 * n + 1, f"bookmarks: {len(toc)}")
    check({(round(p.rect.width), round(p.rect.height)) for p in doc} == {(595, 842)}, "every page is A4")

    openers = [e[2] for e in toc if e[0] == 1 and re.match(r"\d\d ", e[1])]
    check(openers == [3 + per * i for i in range(n)], f"articles open every {per} pages from page 3")

    # --- exercise pages after every article -------------------------------
    exercises, _ = A.load_exercises(arts)
    missing, unshuffled, overflow = [], [], []
    for i, p in enumerate(openers, 1):
        ex = exercises[i]
        tr, sh, ide = (doc[p + k] for k in (1, 2, 3))      # 0-based: opener is p - 1
        tr_t, sh_t, id_t = (tight(pg.get_text()) for pg in (tr, sh, ide))
        if "translation" not in tr_t or "shuffledsentences" not in sh_t or "writingtask2" not in id_t:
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
        if tight(ex["essay"]) not in id_t:
            missing.append(f"{i}:essay")
        # nothing runs past the text box (it ends at 792pt, above the folio)
        for pg in (tr, sh, ide):
            if any(b[3] > 793 and b[1] < 800 for b in pg.get_text("blocks")):
                overflow.append(i)
    check(not missing, f"every sentence (Uzbek, Russian, shuffled), vocabulary pair, idea and essay printed ({len(missing)} missing)"
          + ("" if not missing else f": {missing[:5]}"))
    check(not unshuffled, f"every shuffled sentence is out of order ({len(unshuffled)} in order)")
    check(not overflow, f"exercise pages keep inside their text box ({len(overflow)} overflowing)")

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

    # palette: every vector fill is dodgerblue, an accent, ink/grey, paper or white
    allowed = {A.BLUE, A.INK, A.BODY, A.GREY, A.GREY_SOFT, A.HAIR, A.PAPER, A.HAIR_PAPER,
               "#FFFFFF", "#000000", "#111111"} | {a for a, _ in A.ACCENTS}
    # each glossary panel is a tint of its article's accent
    allowed |= {c for k in range(1, len(A.ACCENTS) + 1) for c in A.glossary_colours(k)}
    allowed = {c.upper() for c in allowed}
    seen = set()
    for p in doc:
        for g in p.get_drawings():
            for key in ("fill", "color"):
                c = g.get(key)
                if c:
                    seen.add(hexcol(c))
    off = sorted(c for c in seen if c not in allowed)
    check(not off, f"palette limited to dodgerblue + accents ({len(off)} other colours)"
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
