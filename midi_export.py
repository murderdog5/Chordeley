"""
コード進行をMIDIファイル（.mid）のバイト列に変換する。

- 1コード = 4/4拍子の1小節（全音符）
- 空のセル（rootが空）は1小節の休符
- 外部ライブラリは使わず、MIDIの書式を直接書き出す
"""

PPQ = 480                  # 4分音符1つ分の細かさ（480分割）
BAR_TICKS = PPQ * 4        # 1小節 = 4分音符4つ = 1920
DEFAULT_TEMPO_BPM = 120
VELOCITY = 90              # 音の強さ（0〜127）
CHANNEL = 0
ROOT_BASE_NOTE = 48        # 音域の既定（register を送らない古い画面用）。48〜59 = C2〜B2（Studio One の表記：60 = C3）

# 音域：和音を置く1オクターブの一番下の音。VST と同じ3つ（画面の既定は C3〜B3 = 60）
REGISTERS = {"C2": 48, "C3": 60, "C4": 72}

# ボイシング（音の高さの並べ方）。VST（Source/ChordModel.cpp）と同じ計算。例は音域 C3〜B3（60）の C → Am → F → G
# "stack"：ルートを音域に置いて上に積む（C 60 64 67 / Am 69 72 76 / F 65 69 72 / G 67 71 74）
# "close"：どの音も音域の1オクターブに入れる（C 60 64 67 / Am 60 64 69 / F 60 65 69 / G 62 67 71）
# "smooth"：前のコードから動く音が一番少ない形（C 60 64 67 / Am 60 64 69 / F 60 65 69 / G 59 62 67）
# "open"：close の上から2番目を1オクターブ下げる（C 52 60 67 / Am 52 60 69 / F 53 60 69 / G 55 62 71）
VOICINGS = ("stack", "close", "smooth", "open")

# ベース音：ルートを 36〜47（C1〜B1）に1つ足して、いつも一番下に置く
# 例：C → 36 + 和音 / 和音が 47 より低い（広げる・C2〜B2 の B = 42 51 59）ときは、さらに1オクターブ下げる（35）
BASS_BASE_NOTE = 36

PITCH_CLASS = {
    "C": 0, "B#": 0,
    "C#": 1, "Db": 1,
    "D": 2,
    "D#": 3, "Eb": 3,
    "E": 4, "Fb": 4,
    "F": 5, "E#": 5,
    "F#": 6, "Gb": 6,
    "G": 7,
    "G#": 8, "Ab": 8,
    "A": 9,
    "A#": 10, "Bb": 10,
    "B": 11, "Cb": 11,
}

# ルートからの距離（半音いくつ上か）
THIRD_INTERVAL = {"maj": 4, "min": 3, "sus2": 2, "sus4": 5, "no3d": None}
FIFTH_INTERVAL = {"perfect": 7, "dim": 6, "aug": 8}
SEVENTH_INTERVAL = {"none": None, "min7": 10, "7": 10, "dom7": 10, "maj7": 11}
TENSION_INTERVAL = {
    "b9": 13, "9": 14, "#9": 15,
    "11": 17, "#11": 18,
    "b13": 20, "13": 21,
}

# 旧形式（qualityだけを持つデータ）の読み替え
LEGACY_QUALITY = {
    "maj": ("maj", "perfect", "none"),
    "min": ("min", "perfect", "none"),
    "7": ("maj", "perfect", "min7"),
    "maj7": ("maj", "perfect", "maj7"),
    "min7": ("min", "perfect", "min7"),
    "dim": ("min", "dim", "none"),
    "aug": ("maj", "aug", "none"),
    "sus2": ("sus2", "perfect", "none"),
    "sus4": ("sus4", "perfect", "none"),
    "7sus4": ("sus4", "perfect", "min7"),
    "no3d": ("no3d", "perfect", "none"),
}


def pitch_class(root):
    """'C' → 0, 'F#' → 6, 'Fs'（モデル表記）→ 6。不明ならNone。"""
    if not root:
        return None
    name = str(root).strip()
    if len(name) >= 2 and name[1] == "s":
        name = name[0] + "#" + name[2:]
    return PITCH_CLASS.get(name)


def normalize_register(value):
    """音域を音の番号にする。48・60・72 か "C2"・"C3"・"C4"。それ以外は 48（これまでの高さ）。"""
    if isinstance(value, str) and value.strip().upper() in REGISTERS:
        return REGISTERS[value.strip().upper()]
    try:
        number = int(value)
    except (TypeError, ValueError):
        return ROOT_BASE_NOTE
    return number if number in REGISTERS.values() else ROOT_BASE_NOTE


def chord_intervals(chord):
    """ルートの音（0〜11）と、ルートからの距離（半音）のリスト。空のセルは (None, [])。
    例：G7 → (7, [0, 4, 7, 10])"""
    pc = pitch_class(chord.get("root"))
    if pc is None:
        return None, []

    if "third" in chord or "fifth" in chord or "seventh" in chord:
        third = chord.get("third", "maj")
        fifth = chord.get("fifth", "perfect")
        seventh = chord.get("seventh", "none")
    else:
        third, fifth, seventh = LEGACY_QUALITY.get(
            chord.get("quality", "maj"), LEGACY_QUALITY["maj"]
        )

    intervals = [0]
    for table, key in (
        (THIRD_INTERVAL, third),
        (FIFTH_INTERVAL, fifth),
        (SEVENTH_INTERVAL, seventh),
    ):
        interval = table.get(key)
        if interval is not None:
            intervals.append(interval)

    for tension in chord.get("tensions") or []:
        tension = str(tension)
        if tension == "b5":
            interval = 6
        elif tension == "#5":
            interval = 8
        else:
            interval = TENSION_INTERVAL.get(tension)
        if interval is not None:
            intervals.append(interval)
    return pc, intervals


def _close_voicing(pc, intervals, base):
    """音域の1オクターブ（base〜base+11）に入れた形。例：base=60 の Am → [60, 64, 69]"""
    return sorted({base + (pc + i) % 12 for i in intervals})


def _movement(a, b):
    """2つの和音の動きの大きさ：それぞれの音から、相手の一番近い音までの距離を足したもの。
    例：C [60,64,67] → Am [60,64,69] は 0+0+2 と 0+0+2 で 4"""
    def nearest(n, to):
        return min(abs(n - m) for m in to)
    return sum(nearest(n, b) for n in a) + sum(nearest(n, a) for n in b)


def _smooth_voicing(pc, intervals, base, previous):
    """close の形を転回（下の音から順に1オクターブ上げる）し、上下1オクターブずらした中から、
    「前のコードからの動き」＋「音域の真ん中からの離れ具合 × 0.5」が一番小さいものを選ぶ。"""
    close = _close_voicing(pc, intervals, base)
    if not previous or not close:
        return close
    centre = base + 6.0
    best, best_cost = None, 1.0e9
    k = len(close)
    for turn in range(k):
        for shift in (-12, 0, 12):
            candidate = sorted(close[i] + (12 if i < turn else 0) + shift for i in range(k))
            if candidate[0] < base - 7 or candidate[-1] > base + 19 or candidate[0] < 0 or candidate[-1] > 127:
                continue   # 音域から離れすぎ
            mean = sum(candidate) / k
            cost = _movement(previous, candidate) + 0.5 * abs(mean - centre)
            if cost < best_cost - 1.0e-9:
                best, best_cost = candidate, cost
    return best if best else close


def _upper_voicing(chord, voicing, base, previous):
    """ベース音を除いた和音"""
    pc, intervals = chord_intervals(chord)
    if pc is None:
        return []
    if voicing == "close":
        return _close_voicing(pc, intervals, base)
    if voicing == "smooth":
        return _smooth_voicing(pc, intervals, base, previous)
    if voicing == "open":
        notes = _close_voicing(pc, intervals, base)
        if len(notes) >= 3 and notes[-2] - 12 >= 0:
            notes[-2] -= 12   # 上から2番目を1オクターブ下げる
            notes.sort()
        return notes
    root_note = base + pc
    return sorted({root_note + i for i in intervals if 0 <= root_note + i <= 127})


def _with_bass(notes, chord, bass):
    """ルートを C1〜B1（36〜47）に足す。和音がそれより低いときは、さらに1オクターブ下げて一番下にする"""
    pc = pitch_class(chord.get("root"))
    if not bass or pc is None or not notes:
        return notes
    low = BASS_BASE_NOTE + pc
    while low >= notes[0] and low >= 12:
        low -= 12
    return [low] + notes if low < notes[0] else notes


def voice_progression(chords, voicing="stack", bass=False, register=ROOT_BASE_NOTE):
    """進行全体をコードごとのノート番号のリストにする。なめらかにつなぐときは前のコードを見る（空のセルは飛ばす）。
    例：C → Am → F → G、voicing="smooth"、register=60 → [60,64,67] [60,64,69] [60,65,69] [59,62,67]"""
    if voicing not in VOICINGS:
        voicing = "stack"
    base = normalize_register(register)
    out, previous = [], []
    for chord in chords:
        chord = chord or {}
        upper = _upper_voicing(chord, voicing, base, previous)
        if upper:
            previous = upper
        out.append(_with_bass(upper, chord, bool(bass)))
    return out


def chord_to_notes(chord, voicing="stack", bass=False, register=ROOT_BASE_NOTE):
    """
    コード1つをMIDIノート番号のリストにする（前のコードは見ないので、なめらかにつなぐは高さをそろえると同じ）。
    例：{root: "G", third: "maj", fifth: "perfect", seventh: "min7"}
        → 55, 59, 62, 65（積み上げ・音域 48）
        voicing="close" なら 48〜59 に入れる → 50, 53, 55, 59
        bass=True ならルートの 43（G）を足す → 43, 55, 59, 62, 65
    """
    return voice_progression([chord], voicing, bass, register)[0]


def _var_len(value):
    """MIDIの可変長数値（7ビットずつ区切る書式）"""
    out = [value & 0x7F]
    value >>= 7
    while value:
        out.append((value & 0x7F) | 0x80)
        value >>= 7
    return bytes(reversed(out))


# MIDIファイル内のトラック名を書く文字コード
# "utf-8"：世界共通の書き方 / "cp932"：日本のWindowsで昔から使われる書き方（Shift-JIS）
# None：トラック名を書かない（DAWはファイル名を使うことが多い）
TRACK_NAME_ENCODING = "utf-8"


def encode_track_name(title, encoding=TRACK_NAME_ENCODING):
    """タイトルをトラック名のバイト列にする。空のタイトルは 'Chordeley'。"""
    text = (title or "").strip() or "Chordeley"
    data = text.encode(encoding, errors="replace")
    # 長すぎる名前は切る（文字の途中で切れないよう、1文字ずつ減らす）
    while len(data) > 127:
        text = text[:-1]
        data = text.encode(encoding, errors="replace")
    return data


# MIDIファイルの形式
# 0：1本のトラックにすべて入れる / 1：テンポ用トラックと音符用トラックに分ける
# Studio Oneでは、形式0だと名前の末尾に「CH1」が付き、形式1だとタイトルだけになる
MIDI_FORMAT = 1


def _track_chunk(events, end_tick):
    """(絶対位置, バイト列) のリストを、1本のトラック（MTrk）にする。"""
    # 同じ位置では「音を止める」を「音を鳴らす」より先に並べる
    events = sorted(events, key=lambda e: (e[0], 0 if e[1][0] & 0xF0 == 0x80 else 1))

    track = bytearray()
    last = 0
    for tick, data in events:
        track += _var_len(tick - last) + data
        last = tick

    # 最後の小節が休符でも長さが残るよう、終端を進行の末尾に置く
    end_tick = max(last, end_tick)
    track += _var_len(end_tick - last) + b"\xFF\x2F\x00"
    return b"MTrk" + len(track).to_bytes(4, "big") + bytes(track)


def progression_to_midi(chords, title="Chordeley", bpm=DEFAULT_TEMPO_BPM,
                        name_encoding=TRACK_NAME_ENCODING, midi_format=MIDI_FORMAT,
                        voicing="stack", bass=False, register=ROOT_BASE_NOTE):
    """
    コード進行（辞書のリスト）を .mid のバイト列にする。
    トラック名には進行のタイトルを書く（name_encoding=None なら書かない）。
    voicing：音の高さの並べ方（VOICINGS のどれか。知らない値は "stack"）
    bass：True ならルートを一番下に足す
    register：音域の一番下の音（48・60・72。それ以外は 48）
    """
    name_events = []
    if name_encoding:
        name = encode_track_name(title, name_encoding)
        name_events.append((0, b"\xFF\x03" + _var_len(len(name)) + name))   # トラック名

    tempo = int(60_000_000 / max(1, bpm))
    conductor_events = [
        (0, b"\xFF\x51\x03" + tempo.to_bytes(3, "big")),                   # テンポ
        (0, b"\xFF\x58\x04\x04\x02\x18\x08"),                              # 4/4拍子
    ]

    note_events = []
    for index, notes in enumerate(voice_progression(chords, voicing, bass, register)):
        start = index * BAR_TICKS
        end = start + BAR_TICKS
        for note in notes:
            note_events.append((start, bytes([0x90 | CHANNEL, note, VELOCITY])))
            note_events.append((end, bytes([0x80 | CHANNEL, note, 0])))

    end_tick = len(chords) * BAR_TICKS

    if midi_format == 1:
        tracks = [
            _track_chunk(conductor_events, end_tick),
            _track_chunk(name_events + note_events, end_tick),
        ]
    else:
        tracks = [_track_chunk(name_events + conductor_events + note_events, end_tick)]

    header = b"MThd" + (6).to_bytes(4, "big") + midi_format.to_bytes(2, "big") \
        + len(tracks).to_bytes(2, "big") + PPQ.to_bytes(2, "big")
    return header + b"".join(tracks)


def safe_filename(title):
    """ファイル名に使えない文字を取り除く。空なら 'Chordeley'。"""
    cleaned = "".join(
        ch for ch in (title or "") if ch not in '\\/:*?"<>|' and ord(ch) >= 32
    ).strip().rstrip(".")
    return (cleaned or "Chordeley")[:80]
