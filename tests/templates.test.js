// テンプレートの移調（static/templates.js）の確認。実行：node tests/templates.test.js
// 期待する結果は VST 版（chordeley-vst の Tests/ProcessorTests.cpp）と同じ
const assert = require("assert");
const path = require("path");
const t = require(path.join(__dirname, "..", "static", "templates.js"));

// 確認しやすい名前にする。例：{root:"A", third:"min", seventh:"min7"} → "Am7"、Bm7b5 → "Bm7b5"
function label(chord) {
    let name = chord.root;
    if (chord.third === "min" && chord.fifth === "dim" && chord.seventh === "none") name += "dim";
    else if (chord.third === "min") name += "m";
    else if (chord.third === "sus2" || chord.third === "sus4") name += chord.third;
    if (chord.seventh === "maj7") name += "M7";
    if (chord.seventh === "min7") name += "7";
    if (chord.fifth === "dim" && !(chord.third === "min" && chord.seventh === "none")) name += "b5";
    if (chord.fifth === "aug") name += "#5";
    if (chord.tensions.length) name += `(${chord.tensions.join(",")})`;
    return name;
}
const names = (chords) => chords.map(label).join(" ");
const make = (root, third = "maj", seventh = "none", fifth = "perfect", tensions = []) => ({ root, third, fifth, seventh, tensions });

let count = 0;
function check(actual, expected, what) {
    assert.strictEqual(actual, expected, what);
    count++;
}

// ---- テンプレートを選んだキーで入れる ----
const expected = {
    C:   { canon: "C G Am Em F C F G",        komuro: "Am F G C",     oudou: "F G Em Am",     marusa: "FM7 E7 Am7 C7" },
    Cm:  { canon: "Cm Gm Ab Eb Fm Cm Fm Gm",  komuro: "Ab Fm Gm Cm",  oudou: "Fm Gm Eb Ab",   marusa: "Fm7 Eb7 AbM7 C7" },
    D:   { canon: "D A Bm F#m G D G A",       komuro: "Bm G A D",     oudou: "G A F#m Bm",    marusa: "GM7 F#7 Bm7 D7" },
    Em:  { canon: "Em Bm C G Am Em Am Bm",    komuro: "C Am Bm Em",   oudou: "Am Bm G C",     marusa: "Am7 G7 CM7 E7" },
    "F#m": { canon: "F#m Dbm D A Bm F#m Bm Dbm", komuro: "D Bm Dbm F#m", oudou: "Bm Dbm A D", marusa: "Bm7 A7 DM7 F#7" },
    Bb:  { canon: "Bb F Gm Dm Eb Bb Eb F",    komuro: "Gm Eb F Bb",   oudou: "Eb F Dm Gm",    marusa: "EbM7 D7 Gm7 Bb7" },
};
for (const [key, byTemplate] of Object.entries(expected)) {
    for (const [id, want] of Object.entries(byTemplate)) {
        check(names(t.templateChordsInKey(id, key)), want, `${key} の ${id}`);
    }
}

// 24 のキーすべてで、コードの数と形がそろっているか（ルートの音だけが主音の分ずれる）
for (const tonic of t.TEMPLATE_ROOT_NAMES) {
    for (const key of [tonic, tonic + "m"]) {
        for (const id of Object.keys(t.progressionTemplates)) {
            const base = t.templateChordsInKey(id, key.endsWith("m") && key.length > 1 ? "Cm" : "C");
            const moved = t.templateChordsInKey(id, key);
            const shift = t.TEMPLATE_ROOT_NAMES.indexOf(tonic);
            check(moved.length, base.length, `${key} の ${id} の数`);
            moved.forEach((chord, i) => {
                const from = t.TEMPLATE_ROOT_NAMES.indexOf(base[i].root);
                check(t.TEMPLATE_ROOT_NAMES.indexOf(chord.root), (from + shift) % 12, `${key} の ${id} の ${i + 1} 番目のルート`);
                check(label({ ...chord, root: "X" }), label({ ...base[i], root: "X" }), `${key} の ${id} の ${i + 1} 番目の形`);
            });
        }
    }
}

// ---- 同主調への置き換え（C メジャーのコード1つ → C マイナー） ----
const minorCases = [
    [make("C"), "Cm"],
    [make("D", "min"), "Ddim"],                       // D F A → D F Ab
    [make("E", "min"), "Eb"],                         // E G B → Eb G Bb
    [make("G", "maj", "min7"), "Gm7"],                // G B D F → G Bb D F
    [make("B", "min", "min7", "dim"), "Bb7"],         // B D F A → Bb D F Ab
    [make("C", "maj", "maj7"), "Cm7"],                // C E G B → C Eb G Bb
    [make("C", "maj", "none", "perfect", ["9"]), "Cm(9)"],
    [make("G", "maj", "none", "perfect", ["9"]), "Gm(b9)"],   // G に足した A は Ab になる
    [make("E", "maj", "min7"), "Eb7"],                // 音階の外（G#）を含む → ルートだけ下げる
    [make("C", "maj", "min7"), "C7"],                 // 音階の外（Bb）を含む → C のまま
    [make("D", "sus2"), "Dsus2"],                     // D Eb Ab は今の欄で表せない → ルートだけ（D は下がらない）
];
for (const [chord, want] of minorCases) {
    check(label(t.toParallelMinor(chord)), want, `${label(chord)} の同主調`);
}

// ---- キーの読み方 ----
check(JSON.stringify(t.parseTemplateKey("F#m")), JSON.stringify({ tonic: 6, minor: true }), "F#m");
check(JSON.stringify(t.parseTemplateKey("Bb")), JSON.stringify({ tonic: 10, minor: false }), "Bb");
check(JSON.stringify(t.parseTemplateKey("")), JSON.stringify({ tonic: 0, minor: false }), "空は C");
check(t.templateChordsInKey("nothing", "C"), null, "ないテンプレート");

// 元のテンプレートは書き換わらない
check(names(t.progressionTemplates.canon.chords), "C G Am Em F C F G", "元のまま");

console.log(`テンプレートの移調：${count} 件すべて合っています`);
