import random

import pytest

from src.normalizer.vn_text import (
    EXTREME_NOISE,
    KEEP,
    TELEX,
    LabelSpace,
    LookupBaseline,
    make_noisy_pair,
    score_normalization,
    skeleton,
    split_words,
    squeeze_repeats,
    strip_accents,
    telex_decode,
    to_telex,
    to_vni,
    vni_decode,
)


def test_strip_accents():
    assert strip_accents("Điện thoại Sting dâu") == "Dien thoai Sting dau"


@pytest.mark.parametrize(
    "raw, expected",
    [
        ("ddieenj", "điện"),
        ("tawng", "tăng"),
        ("ddown", "đơn"),
        ("gias", "giá"),
        ("cuar", "của"),
        ("giamr", "giảm"),
    ],
)
def test_telex_decode_known_artifacts(raw, expected):
    assert telex_decode(raw) == expected


@pytest.mark.parametrize(
    "word", ["điện", "người", "nhất", "khuyến", "quán", "giảm", "tháng", "được"]
)
def test_telex_round_trip(word):
    assert telex_decode(to_telex(word)) == word
    assert telex_decode(to_telex(word, tone_after_vowel=True)) == word


@pytest.mark.parametrize(
    "word", ["điện", "người", "nhất", "khuyến", "quán", "mặt", "tháng", "được"]
)
def test_vni_round_trip(word):
    assert vni_decode(to_vni(word)) == word


def test_vni_rejects_codes_and_units():
    assert vni_decode("sp0042") is None
    assert vni_decode("330ml") is None
    assert vni_decode("t5") is None


def test_squeeze_repeats_keeps_digits():
    assert squeeze_repeats("nhiềuuuu") == "nhiều"
    assert squeeze_repeats("1000000đđđ") == "1000000đ"


def test_extreme_noise_keeps_alignment():
    rng = random.Random(0)
    words = split_words("Tổng doanh thu tháng này của cửa hàng là bao nhiêu tiền")
    for _ in range(50):
        noisy, targets = make_noisy_pair(words, rng, **EXTREME_NOISE)
        assert len(noisy) == len(targets)
        assert " ".join(targets).split() == [w.lower() for w in words]


@pytest.mark.parametrize("word", ["doanh", "thu", "bao", "Pepsi", "2025"])
def test_plain_words_are_not_telex(word):
    assert telex_decode(word) is None


def test_skeleton_merges_teencode_spellings():
    assert skeleton("wán") == skeleton("quán")
    assert skeleton("kó") == skeleton("có")
    assert skeleton("jờ") == skeleton("giờ")


def _space_for(text):
    words = split_words(text)
    _, targets = make_noisy_pair(
        words,
        random.Random(0),
        unaccent_sentence_p=0,
        unaccent_word_p=0,
        lexicon_p=0,
        teen_p=0,
        telex_p=0,
    )
    return words, LabelSpace.build([targets], min_count=1)


def test_unaccented_words_are_always_reachable():
    words, space = _space_for(
        "Tháng này sản phẩm nào bán chạy nhất ở chi nhánh Đà Nẵng"
    )
    noisy, targets = make_noisy_pair(
        words, random.Random(1), unaccent_sentence_p=1, lexicon_p=0, teen_p=0, telex_p=0
    )
    for word, target in zip(noisy, targets):
        label = space.label_for(word, target)
        assert label is not None
        assert space.resolve(word, label).lower() == target


def test_lexicon_noise_is_labelled_with_standard_form():
    words, space = _space_for("doanh thu hôm nay bao nhiêu")
    noisy, targets = make_noisy_pair(
        words,
        random.Random(2),
        unaccent_sentence_p=0,
        unaccent_word_p=0,
        lexicon_p=1,
        teen_p=0,
        telex_p=0,
    )
    assert targets[0] == "doanh thu" and noisy[0] == "dthu"
    assert space.label_for(noisy[0], targets[0]) == "doanh thu"
    assert "doanh thu" in space.candidates("DTHU")


def test_telex_candidate_and_case():
    _, space = _space_for("điện")
    assert TELEX in space.candidates("Ddieenj")
    assert space.resolve("Ddieenj", TELEX) == "Điện"
    assert space.candidates("2025") == {KEEP}


def test_clean_text_canonicalizes_safe_shorthand():
    _, targets = make_noisy_pair(["dthu", "bnhiu"], random.Random(0), lexicon_p=0)
    assert targets == ["doanh", "thu", "bao", "nhiêu"]


def test_question_targets_drop_contextual_shorthand_and_telex():
    words = split_words("tong dthu thangs nay la bn z")
    _, targets = make_noisy_pair(words, random.Random(0), lexicon_p=0, keep_words=set())
    assert targets == [
        "tong",
        "doanh",
        "thu",
        "tháng",
        "nay",
        "la",
        "bao",
        "nhiêu",
        "vậy",
    ]


def test_catalog_words_are_not_telex_decoded():
    _, targets = make_noisy_pair(
        ["Gas", "Max"], random.Random(0), lexicon_p=0, keep_words={"gas", "max"}
    )
    assert targets == ["gas", "max"]
    _, targets = make_noisy_pair(["Galaxy", "Z"], random.Random(0), lexicon_p=0)
    assert targets == ["galaxy", "z"]


def test_lookup_baseline_and_score():
    pairs = [(["dau", "sting"], ["dâu", "sting"])]
    preds = LookupBaseline(pairs).predict_words([["Dau", "sting"]])
    assert preds == [["Dâu", "sting"]]
    scores = score_normalization(preds, pairs)
    assert scores["noisy_word_acc"] == 1.0 and scores["clean_word_acc"] == 1.0
