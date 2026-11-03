from src.normalizer.fuzzy_normalizer import (
    EntityMatcher,
    FuzzyNormalizer,
    LogisticCalibrator,
    edit_distance,
    similarity,
)

CLEAN = [
    "Tháng này doanh thu của quán là bao nhiêu?",
    "Doanh thu hôm nay bao nhiêu?",
    "Chi nhánh nào bán được nhiều nhất?",
    "Sản phẩm nào bán chạy nhất tháng này?",
    "Nhân viên nào làm được nhiều đơn nhất?",
    "Hôm nay bán được bao nhiêu chai Sting dâu?",
    "Điện thoại nào có giá cao nhất?",
    "Giá dầu ăn tăng bao nhiêu?",
]


def build():
    return FuzzyNormalizer().add_texts(CLEAN)


def test_edit_distance():
    assert edit_distance("kitten", "sitting") == 3
    assert edit_distance("ab", "ba") == 1
    assert edit_distance("doanh", "doanh") == 0
    assert edit_distance("abcdef", "x", max_dist=1) == 2
    assert similarity("abc", "abc") == 1.0


def test_restores_accents_from_context():
    norm = build()
    assert (
        norm.normalize("thang nay doanh thu cua quan la bao nhieu?")
        == "tháng này doanh thu của quán là bao nhiêu?"
    )
    assert (
        norm.normalize("Hom nay ban duoc bao nhieu chai Sting dau")
        == "Hôm nay bán được bao nhiêu chai Sting dâu"
    )


def test_slang_dialect_and_telex():
    norm = build()
    assert norm.normalize("dthu hnay bnhiu") == "doanh thu hôm nay bao nhiêu"
    assert (
        norm.normalize("sp mô bán chạy nhứt tháng ni")
        == "sản phẩm nào bán chạy nhất tháng này"
    )
    assert (
        norm.normalize("ddieenj thoaij nao gias cao nhat")
        == "điện thoại nào giá cao nhất"
    )
    assert norm.normalize("wán") == "quán"
    assert norm.normalize("kó bán") == "có bán"
    assert norm.normalize("dthu th nay") == "doanh thu tháng này"


def test_context_keeps_valid_words():
    norm = build()
    assert (
        norm.normalize("chi nhanh nao ban dc nhieu nhat")
        == "chi nhánh nào bán được nhiều nhất"
    )
    assert (
        norm.normalize("Doanh thu 6/2025 la bao nhieu")
        == "Doanh thu 6/2025 là bao nhiêu"
    )
    assert norm.normalize("gia 55.000d") == "giá 55.000đ"


def test_typo_falls_back_to_edit_distance():
    assert (
        build().normalize("doanh thu hom nay bao nhieeu")
        == "doanh thu hôm nay bao nhiêu"
    )


def test_extreme_noise():
    norm = build()
    assert norm.normalize("tie6n2 ma8t5") == "tiền mặt"  # VNI
    assert norm.normalize("thasng nay") == "tháng này"  # Telex tone key mid-word
    assert (
        norm.normalize("doanhthu hom nay baoooo nhieuuuu")
        == "doanh thu hôm nay bao nhiêu"
    )
    assert norm.normalize("DoanhThu thangnay") == "Doanh thu tháng này"
    assert norm.normalize("giá dầu ăn tăng bao nhiêu") == "giá dầu ăn tăng bao nhiêu"
    assert (
        norm.normalize("doanh thu hôm nay bào nhiêu") == "doanh thu hôm nay bao nhiêu"
    )  # wrong tone
    assert norm.normalize("gia 50.000dddd") == "giá 50.000đ"
    assert norm.normalize("ðơn") == "đơn"


def test_tone_placement_follows_corpus_spelling():
    norm = FuzzyNormalizer().add_texts(["tỉ lệ huỷ đơn"])
    assert norm.normalize("ti le huyr don") == "tỉ lệ huỷ đơn"


def test_analyze_flags_unverifiable_and_low_confidence_words():
    norm = build()
    norm.min_confidence = 0.5
    details = {d["input"]: d for d in norm.analyze("dthu thang nay xyzqw")}
    assert details["dthu"]["output"] == "doanh thu" and details["dthu"]["covered"]
    assert details["xyzqw"]["confidence"] == 0.0 and not details["xyzqw"]["covered"]


def test_calibrator_fit_and_persistence(tmp_path):
    rows = [[1.0, x] for x in (-3, -2, -1, 1, 2, 3)]
    calibrator = LogisticCalibrator.fit(
        rows, [False, False, False, True, True, True], steps=500
    )
    assert calibrator.predict([1.0, 3]) > 0.9 > 0.1 > calibrator.predict([1.0, -3])

    norm = build()
    norm.analyze_words(["thang", "nay"])
    features = [norm.calibration_features(d) for d in norm.last_details]
    norm.calibrator = LogisticCalibrator([0.0] * len(features[0]))
    norm.min_confidence = 0.4
    path = tmp_path / "calibrated.json"
    norm.save(str(path))
    loaded = FuzzyNormalizer.load(str(path))
    assert loaded.min_confidence == 0.4
    assert loaded.analyze_words(["thang"])[0] == ("tháng", 0.5)


def test_realword_alternatives_fix_real_word_typos():
    texts = ["doanh thu theo tháng"] * 5 + ["thịt heo"]
    words = ["doanh", "thu", "heo", "tháng"]
    assert FuzzyNormalizer().add_texts(texts).analyze_words(words)[2] == ("heo", 1.0)
    assert (
        FuzzyNormalizer(realword_penalty=2.0)
        .add_texts(texts)
        .analyze_words(words)[2][0]
        == "theo"
    )


def test_save_load(tmp_path):
    path = tmp_path / "lm.json"
    build().save(str(path))
    assert (
        FuzzyNormalizer.load(str(path)).normalize("thang nay doanh thu")
        == "tháng này doanh thu"
    )


def test_entity_matcher_returns_exact_catalog_spelling():
    matcher = EntityMatcher(
        ["Sting dâu 330ml", "Sting dâu", "Dầu ăn Tường An 1L", "Bia Tiger 330ml"]
    )
    name, score = matcher.find("hom nay ban dc bao nhieu sting dau")[0]
    assert name == "Sting dâu" and 0.98 < score < 1.0
    assert matcher.find("sting dâu")[0] == ("Sting dâu", 1.0)
    top = matcher.find("dau an tuong an ban bnhiu")[0]
    assert top[0] == "Dầu ăn Tường An 1L"
    assert matcher.find("bia tigerr 330ml", min_score=0.8)[0][0] == "Bia Tiger 330ml"
    assert matcher.find("coca cola") == []
