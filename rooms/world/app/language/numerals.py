# rooms/world/app/language/numerals.py — Japanese number words: the value of
# a number written in kanji or digits, and how a number and its counter are
# read together. Carried over from the number part of the Yomu plugin's
# yomu/grammar.lua (parseNumber, numberReadings); language/grammar.py offers
# both under the same names.
#
# A value is a Python int, so a number beyond 2**53 keeps every digit (the
# original computes in floating point and rounds there). A run of more than
# MAX_LENGTH characters is no number: no text shall make the arithmetic slow.

_DIGITS = {"〇": 0, "零": 0, "一": 1, "二": 2, "三": 3, "四": 4, "五": 5, "六": 6, "七": 7,
           "八": 8, "九": 9, "壱": 1, "弐": 2, "参": 3}
_DIGITS.update({chr(0xFF10 + d): d for d in range(10)})
_DIGITS.update({str(d): d for d in range(10)})
_SMALL_UNITS = {"十": 10, "百": 100, "千": 1000}
_BIG_UNITS = {"万": 10 ** 4, "億": 10 ** 8, "兆": 10 ** 12}
_SEPARATORS = frozenset("，,")
MAX_LENGTH = 64     # characters of a number; the longest number word in kanji has 31


def parse_number(text):
    """Japanese number words to a number: "四十二" → 42, "三百" → 300,
    "二〇二四" → 2024. None when the text is not a plain number."""
    if len(text) > MAX_LENGTH:
        return None
    total, section, digit = 0, 0, None
    positional, any_part = True, False
    digits = []
    for c in text:
        d = _DIGITS.get(c)
        if d is not None:
            digit = (digit or 0) * 10 + d
            digits.append(d)
            any_part = True
        elif c in _SMALL_UNITS:
            # a written zero before a unit counts as zero, no digit as one
            section += (1 if digit is None else digit) * _SMALL_UNITS[c]
            digit, positional, any_part = None, False, True
        elif c in _BIG_UNITS:
            total += (section + (digit or 0)) * _BIG_UNITS[c]
            if section == 0 and digit is None:
                total += _BIG_UNITS[c]
            section, digit, positional, any_part = 0, None, False, True
        elif c not in _SEPARATORS:
            return None
    if not any_part:
        return None
    if positional:
        n = 0
        for d in digits:
            n = n * 10 + d
        return n
    return total + section + (digit or 0)


# A number and its counter are read together. The tokenizer reads every part
# by itself (一 + 本: いち + ほん); together they change: いっぽん, さんぼん,
# ろっぴゃく, はっさい, さんがい, よじ. Only counters read the Chinese way change
# like this (一組 is ひとくみ), so the rules name the counters they are for.
_SOKUON = {"いち": "いっ", "ろく": "ろっ", "はち": "はっ", "じゅう": "じゅっ", "ひゃく": "ひゃっ"}
_H_TO_P = {"は": "ぱ", "ひ": "ぴ", "ふ": "ぷ", "へ": "ぺ", "ほ": "ぽ"}
_H_TO_B = {"は": "ば", "ひ": "び", "ふ": "ぶ", "へ": "べ", "ほ": "ぼ"}
_KANA_ROW = {kana: row
             for row, row_kana in (("h", "はひふへほ"), ("k", "かきくけこ"),
                                   ("s", "さしすせそ"), ("t", "たちつてと"))
             for kana in row_kana}
_SINO_COUNTERS = frozenset((
    "本 匹 杯 分 分間 泊 発 拍 敗 票 百 回 階 個 箇 件 軒 課 曲 級 巻 脚 機 基 期 球 "
    "か月 ヶ月 ケ月 カ月 箇月 か所 ヶ所 カ所 箇所 歳 才 冊 週 週間 千 足 隻 席 章 種 "
    "種類 色 社 勝 周 世 世紀 世帯 戦 頭 通 点 着 丁 滴 等 兆 体 対 棟 店").split())
# after ん (さん, なん, せん, まん): ぱ行 for some counters, ば行 for others
_P_AFTER_N = frozenset(("分", "分間", "泊", "発", "拍", "敗", "票"))
_B_AFTER_N = frozenset(("本", "匹", "杯", "百"))
# after さん and なん the first kana of these is voiced: さんがい, なんげん, さんぜん, さんぞく
_VOICED_AFTER_N = {"階": "が", "軒": "げ", "千": "ぜ", "足": "ぞ"}
# counter (with its reading) -> how the digit before it is read
_DIGIT_FORMS = {
    "時/じ": {"よん": "よ", "なな": "しち", "きゅう": "く"},
    "時間/じかん": {"よん": "よ", "なな": "しち", "きゅう": "く"},
    "年/ねん": {"よん": "よ"},
    "年間/ねんかん": {"よん": "よ"},
    "年生/ねんせい": {"よん": "よ"},
    "人/にん": {"よん": "よ"},
    "円/えん": {"よん": "よ"},
    "月/がつ": {"よん": "し", "なな": "しち", "きゅう": "く"},
}


class Part:
    """One part of a number: a digit, a unit or the counter. `fixed` is True
    when the book prints this reading, which then stands."""

    __slots__ = ("surface", "reading", "fixed")

    def __init__(self, surface, reading=None, fixed=False):
        self.surface = surface
        self.reading = reading
        self.fixed = fixed


def number_readings(parts):
    """The readings of the parts of a number: its digits and units, and the
    counter (if any) last. Returns the list of readings, one per Part, and
    whether any differs from the given one; (None, None) when a reading is
    missing."""
    out = []
    for p in parts:
        if not p.reading:
            return None, None
        out.append(p.reading)
    changed = False

    def put(i, reading):
        nonlocal changed
        if parts[i].fixed or out[i] == reading:
            return
        out[i] = reading
        changed = True

    # 一人, 二人
    if (len(parts) == 2 and parts[1].surface == "人" and out[1] == "にん"
            and not parts[0].fixed and not parts[1].fixed):
        if out[0] == "いち":
            return ["ひと", "り"], True
        if out[0] == "に":
            return ["ふた", "り"], True
    for i in range(1, len(parts)):
        cur = parts[i]
        pr, cr = out[i - 1], out[i]
        first, rest = cr[0], cr[1:]
        row = _KANA_ROW.get(first)
        forms = _DIGIT_FORMS.get(cur.surface + "/" + cr)
        if forms and pr in forms:
            put(i - 1, forms[pr])
        elif cur.surface in _SINO_COUNTERS and row and not cur.fixed and not parts[i - 1].fixed:
            after_n = pr.endswith("ん")
            sanlike = pr in ("さん", "なん")
            voiced = _VOICED_AFTER_N.get(cur.surface)
            if row == "h":
                if pr in _SOKUON:
                    put(i - 1, _SOKUON[pr])
                    put(i, _H_TO_P[first] + rest)
                elif after_n and cur.surface in _P_AFTER_N:
                    put(i, _H_TO_P[first] + rest)
                elif (after_n and pr != "よん" and cur.surface in _B_AFTER_N
                        and (cur.surface != "百" or sanlike)):
                    put(i, _H_TO_B[first] + rest)
            elif row == "k":
                if pr in _SOKUON and pr != "はち":
                    put(i - 1, _SOKUON[pr])
                elif sanlike and voiced:
                    put(i, voiced + rest)
            elif pr in ("いち", "はち", "じゅう"):
                put(i - 1, _SOKUON[pr])
            elif sanlike and voiced:
                put(i, voiced + rest)
    return out, changed
