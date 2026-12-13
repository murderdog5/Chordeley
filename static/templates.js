// ===== テンプレート進行と、キーへの移調 =====
// テンプレートは C メジャーのコードで書いておき、入れるときに選んだキーへ移す。
//  ・メジャー：そのまま主音の分だけ上げる。例：D の王道進行 → G A F#m Bm
//  ・マイナー：同主調（同じ主音の短調。C メジャーなら C マイナー）のコードに置き換えてから上げる
//      例：C マイナーのカノン → Cm Gm Ab Eb Fm Cm Fm Gm
// VST 版（chordeley-vst の ChordModel.cpp）と同じ計算にしている

const TEMPLATE_ROOT_NAMES = ["C", "Db", "D", "Eb", "E", "F", "F#", "G", "Ab", "A", "Bb", "B"];

const progressionTemplates = {
    canon: {
        name: "カノン進行",
        chords: [
            { root: "C", third: "maj", fifth: "perfect", seventh: "none", tensions: [] },
            { root: "G", third: "maj", fifth: "perfect", seventh: "none", tensions: [] },
            { root: "A", third: "min", fifth: "perfect", seventh: "none", tensions: [] },
            { root: "E", third: "min", fifth: "perfect", seventh: "none", tensions: [] },
            { root: "F", third: "maj", fifth: "perfect", seventh: "none", tensions: [] },
            { root: "C", third: "maj", fifth: "perfect", seventh: "none", tensions: [] },
            { root: "F", third: "maj", fifth: "perfect", seventh: "none", tensions: [] },
            { root: "G", third: "maj", fifth: "perfect", seventh: "none", tensions: [] }
        ]
    },
    komuro: {
        name: "小室進行",
        chords: [
            { root: "A", third: "min", fifth: "perfect", seventh: "none", tensions: [] },
            { root: "F", third: "maj", fifth: "perfect", seventh: "none", tensions: [] },
            { root: "G", third: "maj", fifth: "perfect", seventh: "none", tensions: [] },
            { root: "C", third: "maj", fifth: "perfect", seventh: "none", tensions: [] }
        ]
    },
    oudou: {
        name: "王道進行",
        chords: [
            { root: "F", third: "maj", fifth: "perfect", seventh: "none", tensions: [] },
            { root: "G", third: "maj", fifth: "perfect", seventh: "none", tensions: [] },
            { root: "E", third: "min", fifth: "perfect", seventh: "none", tensions: [] },
            { root: "A", third: "min", fifth: "perfect", seventh: "none", tensions: [] }
        ]
    },
    marusa: {
        name: "丸サ進行",
        chords: [
            { root: "F", third: "maj", fifth: "perfect", seventh: "maj7", tensions: [] },
            { root: "E", third: "maj", fifth: "perfect", seventh: "min7", tensions: [] },
            { root: "A", third: "min", fifth: "perfect", seventh: "min7", tensions: [] },
            { root: "C", third: "maj", fifth: "perfect", seventh: "min7", tensions: [] }
        ]
    }
};

// ルートからの距離（半音）。no3d（3度なし）と none（7度なし）は音がないので載せない
const TEMPLATE_THIRD_STEPS = { maj: 4, min: 3, sus2: 2, sus4: 5 };
const TEMPLATE_FIFTH_STEPS = { perfect: 7, dim: 6, aug: 8 };
const TEMPLATE_SEVENTH_STEPS = { min7: 10, maj7: 11 };
const TEMPLATE_TENSION_STEPS = { b9: 1, "9": 2, "#9": 3, "11": 5, "#11": 6, b13: 8, "13": 9 };

// C メジャーの音階（C D E F G A B）
const C_MAJOR_SCALE = [0, 2, 4, 5, 7, 9, 11];
// C メジャー → C マイナー（自然的短音階）で半音下がる音：E→Eb、A→Ab、B→Bb
const LOWER_IN_PARALLEL_MINOR = { 4: 3, 9: 8, 11: 10 };

function lowerInParallelMinor(pitchClass) {
    return pitchClass in LOWER_IN_PARALLEL_MINOR ? LOWER_IN_PARALLEL_MINOR[pitchClass] : pitchClass;
}

function stepName(table, step) {
    return Object.keys(table).find(function(name) { return table[name] === step; });
}

function copyTemplateChord(chord) {
    return {
        root: chord.root,
        third: chord.third,
        fifth: chord.fifth,
        seventh: chord.seventh,
        tensions: (chord.tensions || []).slice()
    };
}

// C メジャーで書いたコード1つを、同主調（C マイナー）のコードにする
//  ・音階の音だけでできたコード：構成音の E・A・B を半音下げ、形を決め直す（Am → Ab、G → Gm、FM7 → Fm7）
//  ・音階の外の音を含むコード（丸サ進行の E7・C7 など）：ルートだけ下げ、形はそのまま（E7 → Eb7、C7 → C7）
function toParallelMinor(chord) {
    const result = copyTemplateChord(chord);
    const root = TEMPLATE_ROOT_NAMES.indexOf(chord.root);
    if (root < 0) {
        return result;   // 空のセル
    }

    const parts = [];   // [欄の名前, 距離の表, 今の距離]
    if (chord.third in TEMPLATE_THIRD_STEPS) parts.push(["third", TEMPLATE_THIRD_STEPS, TEMPLATE_THIRD_STEPS[chord.third]]);
    if (chord.fifth in TEMPLATE_FIFTH_STEPS) parts.push(["fifth", TEMPLATE_FIFTH_STEPS, TEMPLATE_FIFTH_STEPS[chord.fifth]]);
    if (chord.seventh in TEMPLATE_SEVENTH_STEPS) parts.push(["seventh", TEMPLATE_SEVENTH_STEPS, TEMPLATE_SEVENTH_STEPS[chord.seventh]]);
    (chord.tensions || []).forEach(function(tension) {
        if (String(tension) in TEMPLATE_TENSION_STEPS) {
            parts.push(["tension", TEMPLATE_TENSION_STEPS, TEMPLATE_TENSION_STEPS[String(tension)]]);
        }
    });

    const newRoot = lowerInParallelMinor(root);
    result.root = TEMPLATE_ROOT_NAMES[newRoot];

    const diatonic = [0].concat(parts.map(function(part) { return part[2]; }))
        .every(function(step) { return C_MAJOR_SCALE.includes((root + step) % 12); });
    if (!diatonic) {
        return result;
    }

    const moved = copyTemplateChord(result);
    moved.tensions = [];
    for (const [field, table, step] of parts) {
        const newStep = (lowerInParallelMinor((root + step) % 12) - newRoot + 12) % 12;
        const name = stepName(table, newStep);
        if (name === undefined) {
            return result;   // 今の欄の選び方で表せない形になるときは、ルートだけ下げる
        }
        if (field === "tension") {
            moved.tensions.push(name);
        } else {
            moved[field] = name;
        }
    }
    return moved;
}

function transposeTemplateChord(chord, semitones) {
    const result = copyTemplateChord(chord);
    const root = TEMPLATE_ROOT_NAMES.indexOf(chord.root);
    if (root >= 0) {
        result.root = TEMPLATE_ROOT_NAMES[(root + semitones + 1200) % 12];
    }
    return result;
}

// キーの書き方："C"〜"B" はメジャー、"Cm"〜"Bm" はマイナー（例："F#m" = F# マイナー）
function parseTemplateKey(key) {
    const text = String(key || "C");
    const minor = text.length > 1 && text.endsWith("m");
    const tonic = TEMPLATE_ROOT_NAMES.indexOf(minor ? text.slice(0, -1) : text);
    return { tonic: tonic < 0 ? 0 : tonic, minor: minor && tonic >= 0 };
}

// テンプレートのコードを、選んだキーにして返す。例：templateChordsInKey("oudou", "Em") → Am Bm G C
function templateChordsInKey(templateId, key) {
    const template = progressionTemplates[templateId];
    if (!template) {
        return null;
    }
    const { tonic, minor } = parseTemplateKey(key);
    return template.chords.map(function(chord) {
        return transposeTemplateChord(minor ? toParallelMinor(chord) : chord, tonic);
    });
}

// 動作確認（node tests/templates.test.js）から使う。画面では使わない
if (typeof module !== "undefined" && module.exports) {
    module.exports = {
        TEMPLATE_ROOT_NAMES,
        progressionTemplates,
        toParallelMinor,
        transposeTemplateChord,
        parseTemplateKey,
        templateChordsInKey
    };
}
