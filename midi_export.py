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
ROOT_BASE_NOTE = 48        # C3。ルート音は48〜59（C3〜B3）に置く

# ボイシング（音の高さの並べ方）
# "stack"：ルートから上に積む（例：Am = 57, 60, 64）
# "close"：どの音も 48〜59 の1オクターブに入れる（例：Am = 48, 52, 57。コードが変わっても高さがそろう）
VOICINGS = ("stack", "close")

# ベース音：ルートを1オクターブ下（36〜47）に1つ足して、いつも一番下に置く
# 例：C → 36 + 48, 52, 55 / 高さをそろえる Am → 45 + 48, 52, 57
BASS_BASE_NOTE = ROOT_BASE_NOTE - 12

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


def chord_to_notes(chord, voicing="stack", bass=False):
    """
    コード1つをMIDIノート番号のリストにする。
    例：{root: "G", third: "maj", fifth: "perfect", seventh: "min7"}
        → G3(55), B3(59), D4(62), F4(65)
        voicing="close" なら 48〜59 に折りたたむ → 50, 53, 55, 59
        bass=True ならルートの 43（G）を足す → 43, 55, 59, 62, 65
    """
    pc = pitch_class(chord.get("root"))
    if pc is None:
        return []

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

    if voicing == "close":
        notes = {ROOT_BASE_NOTE + (pc + i) % 12 for i in intervals}
    else:
        root_note = ROOT_BASE_NOTE + pc
        notes = {root_note + i for i in intervals if 0 <= root_note + i <= 127}

    if bass:
        notes.add(BASS_BASE_NOTE + pc)
    return sorted(notes)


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
                        voicing="stack", bass=False):
    """
    コード進行（辞書のリスト）を .mid のバイト列にする。
    トラック名には進行のタイトルを書く（name_encoding=None なら書かない）。
    voicing：音の高さの並べ方（"stack" か "close"。知らない値は "stack"）
    bass：True ならルートを一番下に足す
    """
    if voicing not in VOICINGS:
        voicing = "stack"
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
    for index, chord in enumerate(chords):
        start = index * BAR_TICKS
        end = start + BAR_TICKS
        for note in chord_to_notes(chord or {}, voicing, bool(bass)):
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
