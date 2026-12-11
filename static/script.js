// ===== ダークモード =====
// 選んだテーマは localStorage に "light" か "dark" で保存する
// 未保存のときは、OSの設定（ダーク／ライト）に合わせる
const THEME_STORAGE_KEY = "chordeley-theme";
const theme_toggles = document.querySelectorAll(".theme-toggle");
const systemDarkQuery = window.matchMedia("(prefers-color-scheme: dark)");

function getSavedTheme() {
    try {
        const saved = localStorage.getItem(THEME_STORAGE_KEY);
        return saved === "light" || saved === "dark" ? saved : null;
    } catch (error) {
        return null;
    }
}

function applyTheme(theme) {
    document.documentElement.dataset.theme = theme;

    // ボタンには「押すと切り替わる先」のアイコンを表示する
    theme_toggles.forEach(function(button) {
        const isDark = theme === "dark";
        button.textContent = isDark ? "☀" : "☾";
        button.title = isDark ? "ライトモードにする" : "ダークモードにする";
        button.setAttribute("aria-pressed", String(isDark));
    });
}

theme_toggles.forEach(function(button) {
    button.addEventListener("click", function() {
        const nextTheme =
            document.documentElement.dataset.theme === "dark" ? "light" : "dark";
        applyTheme(nextTheme);

        try {
            localStorage.setItem(THEME_STORAGE_KEY, nextTheme);
        } catch (error) {
            // 保存できない環境でも、表示の切り替えだけは行う
        }
    });
});

// 自分で選んでいないときは、OSの設定変更に追従する
systemDarkQuery.addEventListener("change", function(event) {
    if (getSavedTheme() === null) {
        applyTheme(event.matches ? "dark" : "light");
    }
});

applyTheme(getSavedTheme() || (systemDarkQuery.matches ? "dark" : "light"));

let selectedRoot = null;
let selectedThird = "maj";
let selectedFifth = "perfect";
let selectedSeventh = "none";
let selectedTensions = []; 

// 進行記録リスト（現在ダミーデータ配置）
let progression = [
    { root: "C", third: "maj", fifth: "perfect", seventh: "none", tensions: [] },
    { root: "F", third: "maj", fifth: "perfect", seventh: "none", tensions: [] },
    { root: "G", third: "maj", fifth: "perfect", seventh: "min7", tensions: [] },
    { root: "C", third: "maj", fifth: "perfect", seventh: "none", tensions: [] },
    { root: "A", third: "min", fifth: "perfect", seventh: "none", tensions: [] }
];
// ===== コード編集欄の取得 =====
const root_select = document.getElementById("root-select");
const third_select = document.getElementById("third-select");
const fifth_select = document.getElementById("fifth-select");
const seventh_select = document.getElementById("seventh-select");
const tension_checkboxes = document.querySelectorAll(".tension-checkbox");
const tension_summary = document.getElementById("tension-summary");
const model_select = document.getElementById("model-select");
const gamma_slider = document.getElementById("gamma-slider");
const gamma_value = document.getElementById("gamma-value");
const recommend_root_select = document.getElementById("recommend-root-select");
const shuffle_recommend_button = document.getElementById("shuffle-recommend-btn");
const template_select = document.getElementById("template-select");
const slot_choice_selects = [root_select, third_select, fifth_select, seventh_select];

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

// どの入力項目が変わっても、選択中セルを即座に更新する
root_select.addEventListener("change", updateSelectedChordFromControls);
third_select.addEventListener("change", updateSelectedChordFromControls);
fifth_select.addEventListener("change", updateSelectedChordFromControls);
seventh_select.addEventListener("change", updateSelectedChordFromControls);

tension_checkboxes.forEach(function(checkbox) {
    checkbox.addEventListener("change", updateSelectedChordFromControls);
});

model_select.addEventListener("change", loadRecommendations);
recommend_root_select.addEventListener("change", loadRecommendations);
gamma_slider.addEventListener("input", function() {
    gamma_value.textContent = `${Math.round(Number(gamma_slider.value) * 100)}%`;
    loadRecommendations();
});

if (shuffle_recommend_button) {
    shuffle_recommend_button.addEventListener("click", function() {
        loadRecommendations({
            startRank: 1,
            endRank: recommendationEndRankForAdventure(),
            displayCount: 3,
            shuffle: true
        });
    });
}


if (template_select) {
    template_select.addEventListener("change", function() {
        if (!template_select.value) {
            return;
        }
        insertTemplateProgression(template_select.value);
        template_select.value = "";
    });
}

function syncSelectChoiceButtons(select) {
    const group = select.nextElementSibling;
    if (!group || !group.classList.contains("single-choice-group")) {
        return;
    }

    group.querySelectorAll("button").forEach(function(button) {
        button.classList.toggle("is-selected", button.dataset.value === select.value);
    });
}

function enhanceSelectAsSingleChoice(select) {
    const group = document.createElement("div");
    group.classList.add("single-choice-group");

    Array.from(select.options).forEach(function(option) {
        const button = document.createElement("button");
        button.type = "button";
        button.dataset.value = option.value;
        button.textContent = option.textContent;
        button.addEventListener("click", function() {
            if (select.value === option.value) {
                return;
            }
            select.value = option.value;
            syncSelectChoiceButtons(select);
            select.dispatchEvent(new Event("change", { bubbles: true }));
        });
        group.appendChild(button);
    });

    select.classList.add("native-select-hidden");
    select.insertAdjacentElement("afterend", group);
    select.addEventListener("change", function() {
        syncSelectChoiceButtons(select);
    });
    syncSelectChoiceButtons(select);
}

slot_choice_selects.forEach(enhanceSelectAsSingleChoice);

// ===== よく使うコード（ワンボタン） =====
// 例：Root が A のとき「m7」を押す → Am7（min・perfect・7・テンションなし）
// 6 と dim7 は、今の入力方法と同じく「13」のテンションで表す
const QUALITY_PRESETS = [
    { label: "maj",   third: "maj",  fifth: "perfect", seventh: "none", tensions: [] },
    { label: "m",     third: "min",  fifth: "perfect", seventh: "none", tensions: [] },
    { label: "7",     third: "maj",  fifth: "perfect", seventh: "min7", tensions: [] },
    { label: "maj7",  third: "maj",  fifth: "perfect", seventh: "maj7", tensions: [] },
    { label: "m7",    third: "min",  fifth: "perfect", seventh: "min7", tensions: [] },
    { label: "mM7",   third: "min",  fifth: "perfect", seventh: "maj7", tensions: [] },
    { label: "m7b5",  third: "min",  fifth: "dim",     seventh: "min7", tensions: [] },
    { label: "dim",   third: "min",  fifth: "dim",     seventh: "none", tensions: [] },
    { label: "dim7",  third: "min",  fifth: "dim",     seventh: "none", tensions: ["13"] },
    { label: "aug",   third: "maj",  fifth: "aug",     seventh: "none", tensions: [] },
    { label: "sus2",  third: "sus2", fifth: "perfect", seventh: "none", tensions: [] },
    { label: "sus4",  third: "sus4", fifth: "perfect", seventh: "none", tensions: [] },
    { label: "7sus4", third: "sus4", fifth: "perfect", seventh: "min7", tensions: [] },
    { label: "6",     third: "maj",  fifth: "perfect", seventh: "none", tensions: ["13"] },
    { label: "m6",    third: "min",  fifth: "perfect", seventh: "none", tensions: ["13"] },
    { label: "add9",  third: "maj",  fifth: "perfect", seventh: "none", tensions: ["9"] }
];

const quality_preset_group = document.getElementById("quality-preset-group");

function currentControlTensions() {
    return Array.from(tension_checkboxes)
        .filter(function(checkbox) { return checkbox.checked; })
        .map(function(checkbox) { return checkbox.value; })
        .sort();
}

// 今の編集欄と同じ形のボタンを選択状態にする
function syncQualityPresets() {
    if (!quality_preset_group) {
        return;
    }
    const tensions = currentControlTensions().join(",");
    quality_preset_group.querySelectorAll("button").forEach(function(button) {
        const preset = QUALITY_PRESETS[Number(button.dataset.index)];
        button.classList.toggle("is-selected",
            preset.third === third_select.value &&
            preset.fifth === fifth_select.value &&
            preset.seventh === seventh_select.value &&
            [...preset.tensions].sort().join(",") === tensions);
    });
}

function applyQualityPreset(preset) {
    third_select.value = preset.third;
    fifth_select.value = preset.fifth;
    seventh_select.value = preset.seventh;
    slot_choice_selects.forEach(syncSelectChoiceButtons);
    tension_checkboxes.forEach(function(checkbox) {
        checkbox.checked = preset.tensions.includes(checkbox.value);
    });
    syncTensionChoiceButtons();
    updateSelectedChordFromControls();
}

if (quality_preset_group) {
    QUALITY_PRESETS.forEach(function(preset, index) {
        const button = document.createElement("button");
        button.type = "button";
        button.dataset.index = String(index);
        button.textContent = preset.label;
        button.addEventListener("click", function() {
            applyQualityPreset(preset);
        });
        quality_preset_group.appendChild(button);
    });
}

function syncTensionChoiceButtons() {
    tension_checkboxes.forEach(function(checkbox) {
        const label = checkbox.closest("label");
        if (label) {
            label.classList.toggle("is-selected", checkbox.checked);
        }
    });
}

function cloneChord(chord) {
    return normalizeChord(chord);
}

function isBlankChord(chord) {
    const normalizedChord = normalizeChord(chord);
    return !normalizedChord.root && normalizedChord.tensions.length === 0;
}

function insertTemplateProgression(templateId) {
    const template = progressionTemplates[templateId];

    if (!template) {
        return;
    }

    const insertIndex = Math.max(0, Math.min(selectedChordIndex, progression.length));
    const templateChords = template.chords.map(cloneChord);
    const replaceCount = isBlankChord(progression[insertIndex]) ? 1 : 0;

    clearFloatingRecommendations();
    progression.splice(insertIndex, replaceCount, ...templateChords);
    selectedChordIndex = insertIndex;

    renderProgression(insertIndex);
    loadRecommendations();

    console.log(`${template.name}を追加しました:`, progression);
}

function blankChord() {
    return {
        root: "",
        third: "maj",
        fifth: "perfect",
        seventh: "none",
        tensions: []
    };
}

function chordFromLegacyQuality(root, quality, tensions = []) {
    const tensionList = Array.isArray(tensions) ? [...tensions] : [];
    let third = "maj";
    let fifth = "perfect";
    let seventh = "none";

    if (quality === "min") {
        third = "min";
    }
    else if (quality === "7") {
        seventh = "min7";
    }
    else if (quality === "maj7") {
        seventh = "maj7";
    }
    else if (quality === "min7") {
        third = "min";
        seventh = "min7";
    }
    else if (quality === "dim") {
        third = "min";
        fifth = "dim";
    }
    else if (quality === "aug") {
        fifth = "aug";
    }
    else if (quality === "sus2") {
        third = "sus2";
    }
    else if (quality === "7sus2") {
        third = "sus2";
        seventh = "min7";
    }
    else if (quality === "sus4") {
        third = "sus4";
    }
    else if (quality === "7sus4") {
        third = "sus4";
        seventh = "min7";
    }
    else if (quality === "no3d") {
        third = "no3d";
    }

    return normalizeChord({
        root: root || "",
        third: third,
        fifth: fifth,
        seventh: seventh,
        tensions: tensionList
    });
}

function normalizeChord(chord) {
    if (!chord) {
        return blankChord();
    }

    if (chord.third === undefined || chord.fifth === undefined || chord.seventh === undefined) {
        return chordFromLegacyQuality(
            chord.root || "",
            chord.quality || "maj",
            chord.tensions || []
        );
    }

    let fifth = chord.fifth || "perfect";
    const tensions = Array.isArray(chord.tensions)
        ? chord.tensions.map(String).filter(Boolean)
        : [];
    const normalizedTensions = [];

    tensions.forEach(function(tension) {
        if (tension === "b5") {
            fifth = "dim";
            return;
        }
        if (tension === "#5") {
            fifth = "aug";
            return;
        }
        if (!normalizedTensions.includes(tension)) {
            normalizedTensions.push(tension);
        }
    });

    return {
        root: chord.root || "",
        third: chord.third || "maj",
        fifth: fifth,
        seventh: chord.seventh === "7" || chord.seventh === "dom7"
            ? "min7"
            : chord.seventh || "none",
        tensions: canonicalUiTensions(normalizedTensions)
    };
}

// モデルのコード文字列を、現在の編集データ形式へ変換する
function legacyFromModelChord(modelChord) {
    if (!/^[A-G]/.test(modelChord)) {
        return null;
    }

    let root = modelChord[0];
    let suffix = modelChord.slice(1);
    const accidental = modelChord[1];
    /*

    // 2文字目のs・bを臨時記号として扱う。
    const accidental = modelChord[1];
    */
    const isSharpRoot = accidental === "s" && !modelChord.startsWith(`${root}sus`);
    if (isSharpRoot || accidental === "b") {
        root += accidental === "s" ? "#" : "b";
        suffix = modelChord.slice(2);
    }

    // モデルの異名同音表記を、現在のルート選択肢へ合わせる
    const rootAliases = {
        "C#": "Db",
        "D#": "Eb",
        "G#": "Ab",
        "A#": "Bb",
        "Gb": "F#",
        "E#": "F",
        "B#": "C",
        "Fb": "E",
        "Cb": "B"
    };

    root = rootAliases[root] || root;

    let quality = "maj";
    let rest = suffix;
    let matchedQualityPrefix = "";

    const qualityPatterns = [
        ["min7", "min7"],
        ["maj7", "maj7"],
        ["sus2", "sus2"],
        ["sus4", "sus4"],
        ["no3d", "no3d"],
        ["dim", "dim"],
        ["aug", "aug"],
        ["min", "min"],
        ["maj", "maj"],
        ["7", "7"]
    ];

    for (const pattern of qualityPatterns) {
        const suffixText = pattern[0];
        const qualityText = pattern[1];

        if (rest.startsWith(suffixText)) {
            quality = qualityText;
            matchedQualityPrefix = suffixText;
            rest = rest.slice(suffixText.length);
            break;
        }
    }

    const hasAddPrefix = rest.startsWith("add");
    if (hasAddPrefix) {
        rest = rest.slice(3);
    }

    if (
        quality === "maj" &&
        matchedQualityPrefix === "maj" &&
        !hasAddPrefix &&
        /^[0-9bs#]/.test(rest)
    ) {
        quality = "maj7";
    }
    else if (quality === "maj" && !hasAddPrefix && /^[0-9bs#]/.test(rest)) {
        quality = "7";
    }
    if (quality === "min" && !hasAddPrefix && /^[0-9bs#]/.test(rest)) {
        quality = "min7";
    }

    const tensions = [];
    const tensionPatterns = [
        ["13b5", "13"],
        ["13s11", "13"],
        ["13#11", "13"],
        ["9s11", "9"],
        ["9#11", "9"],
        ["9s5", "9"],
        ["9#5", "9"],
        ["11s5", "11"],
        ["11#5", "11"],
        ["13b", "b13"],
        ["b13", "b13"],
        ["11s", "#11"],
        ["s11", "#11"],
        ["#11", "#11"],
        ["s9", "#9"],
        ["9s", "#9"],
        ["#9", "#9"],
        ["b9", "b9"],
        ["s5", "#5"],
        ["5s", "#5"],
        ["#5", "#5"],
        ["b5", "b5"],
        ["13", "13"],
        ["11", "11"],
        ["9", "9"],
        ["6", "13"]
    ];

    let safety = 0;
    while (rest.length > 0 && safety < 12) {
        safety += 1;
        const matched = tensionPatterns.find(function(pattern) {
            return rest.startsWith(pattern[0]);
        });

        if (!matched) {
            return null;
        }

        tensions.push(matched[1]);
        rest = rest.slice(matched[0].length);
    }

    return {
        root: root,
        quality: quality,
        tensions: tensions
    };
}


// ===== コードをjson形式から表示用文字列へ変換 =====
function uiTensionSet(tensions = []) {
    return new Set(tensions.map(function(tension) {
        return String(tension);
    }));
}

function modelDominantExtension(tensionSet) {
    const extensionTensions = new Set([...tensionSet].filter(function(tension) {
        return tension !== "b5" && tension !== "#5";
    }));
    const fifthSuffix = tensionSet.has("b5")
        ? "b5"
        : tensionSet.has("#5")
            ? "#5"
            : "";

    if (extensionTensions.has("13") && extensionTensions.has("b9")) {
        return `13b9${fifthSuffix}`;
    }
    if (extensionTensions.has("b13")) {
        return `13b${fifthSuffix}`;
    }
    if (extensionTensions.has("13")) {
        return `13${fifthSuffix}`;
    }
    if (extensionTensions.has("#11")) {
        return `11s${fifthSuffix}`;
    }
    if (extensionTensions.has("11")) {
        return `11${fifthSuffix}`;
    }
    if (extensionTensions.has("#9")) {
        return `7s9${fifthSuffix}`;
    }
    if (extensionTensions.has("b9")) {
        return `7b9${fifthSuffix}`;
    }
    if (extensionTensions.has("9")) {
        return `9${fifthSuffix}`;
    }
    return `7${fifthSuffix}`;
}

function modelPlainExtension(prefix, tensionSet) {
    const extensionTensions = new Set([...tensionSet].filter(function(tension) {
        return tension !== "b5" && tension !== "#5";
    }));
    const fifthSuffix = tensionSet.has("b5")
        ? "b5"
        : tensionSet.has("#5")
            ? "#5"
            : "";

    if (extensionTensions.has("11") && extensionTensions.has("b13")) {
        return `${prefix}1113b${fifthSuffix}`;
    }
    if (extensionTensions.has("13") && extensionTensions.has("#11")) {
        return `${prefix}1311s${fifthSuffix}`;
    }
    if (extensionTensions.has("9") && extensionTensions.has("#11")) {
        return `${prefix}911s${fifthSuffix}`;
    }
    if (extensionTensions.has("b13")) {
        return `${prefix}13b${fifthSuffix}`;
    }
    if (extensionTensions.has("13")) {
        return `${prefix}13${fifthSuffix}`;
    }
    if (extensionTensions.has("11") || extensionTensions.has("#11")) {
        return extensionTensions.has("11") ? `${prefix}11${fifthSuffix}` : `${prefix}11s${fifthSuffix}`;
    }
    if (extensionTensions.has("9")) {
        return `${prefix}9${fifthSuffix}`;
    }
    if (extensionTensions.has("#9")) {
        return `${prefix}#9${fifthSuffix}`;
    }
    if (extensionTensions.has("b9")) {
        return `${prefix}b9${fifthSuffix}`;
    }
    return `${prefix}${fifthSuffix}`;
}

function tensionModelLabel(tension) {
    if (tension === "#9") {
        return "#9";
    }
    if (tension === "#11") {
        return "#11";
    }
    return tension;
}

function chordLabelFromParts(chordInput, useModelRoot = true) {
    const chord = normalizeChord(chordInput);
    if (!chord.root) {
        return "";
    }

    const root = useModelRoot ? chord.root.replace("#", "s") : chord.root;
    const third = chord.third;
    const fifth = chord.fifth;
    const seventh = chord.seventh;
    const tensions = canonicalUiTensions(chord.tensions || []);
    const tensionText = tensions.map(tensionModelLabel).join("");
    const singleTension = tensions.length === 1 ? tensions[0] : null;
    const naturalSingleTension = singleTension !== null && ["9", "11", "13"].includes(singleTension);
    const naturalTensions = tensions.filter(function(tension) {
        return ["9", "11", "13"].includes(tension);
    });
    const primaryNaturalTension = naturalTensions.sort(function(left, right) {
        return {"9": 0, "11": 1, "13": 2}[right] - {"9": 0, "11": 1, "13": 2}[left];
    })[0] || null;
    const remainingTensionText = primaryNaturalTension === null
        ? tensionText
        : tensions
            .filter(function(tension) {
                return tension !== primaryNaturalTension;
            })
            .map(tensionModelLabel)
            .join("");
    const fifthSuffix = fifth === "dim" ? "b5" : fifth === "aug" ? "#5" : "";
    const qualityText = third === "maj" ? "" : third;

    if (third === "min" && fifth === "dim" && seventh === "none" && tensions.length === 0) {
        return root + "dim";
    }
    if (third === "min" && fifth === "dim" && seventh === "none" && tensions.length === 1 && singleTension === "13") {
        return root + "dim7";
    }
    if (third === "maj" && fifth === "aug" && seventh === "none" && tensions.length === 0) {
        return root + "aug";
    }

    if (third === "sus2" || third === "sus4") {
        if (tensions.length === 0) {
            if (seventh === "none") {
                return root + third + fifthSuffix;
            }
            if (seventh === "min7") {
                return root + "7" + third + fifthSuffix;
            }
            return root + third + "maj7" + fifthSuffix;
        }
        if (seventh === "none") {
            return root + third + "add" + tensionText + fifthSuffix;
        }
        if (seventh === "min7") {
            return root + "7" + third + "add" + tensionText + fifthSuffix;
        }
        return root + third + "maj7" + tensionText + fifthSuffix;
    }

    if (tensions.length === 0) {
        if (seventh === "none") {
            if (third === "maj" && fifthSuffix) {
                return root + "add" + fifthSuffix;
            }
            return root + qualityText + fifthSuffix;
        }
        if (seventh === "min7") {
            return root + qualityText + "7" + fifthSuffix;
        }
        return root + qualityText + "maj7" + fifthSuffix;
    }

    if (seventh === "none") {
        if (tensions.length === 1 && singleTension === "13" && fifth === "perfect") {
            return root + qualityText + "6";
        }
        return root + qualityText + "add" + tensionText + fifthSuffix;
    }
    if (seventh === "min7") {
        if (primaryNaturalTension !== null && third !== "sus2" && third !== "sus4") {
            return root + qualityText + primaryNaturalTension + remainingTensionText + fifthSuffix;
        }
        if (tensions.length === 1 && naturalSingleTension && fifth === "perfect") {
            return root + qualityText + singleTension;
        }
        return root + qualityText + "7" + tensionText + fifthSuffix;
    }
    if (primaryNaturalTension !== null && third !== "sus2" && third !== "sus4") {
        return root + qualityText + "maj" + primaryNaturalTension + remainingTensionText + fifthSuffix;
    }
    if (tensions.length === 1 && naturalSingleTension && fifth === "perfect") {
        return root + qualityText + "maj" + singleTension;
    }
    return root + qualityText + "maj7" + tensionText + fifthSuffix;
}

function toModelChord(chordOrRoot, third = "maj", fifth = "perfect", seventh = "none", tensions = []) {
    if (typeof chordOrRoot === "object") {
        return chordLabelFromParts(chordOrRoot, true);
    }
    return chordLabelFromParts({
        root: chordOrRoot,
        third: third,
        fifth: fifth,
        seventh: seventh,
        tensions: tensions
    }, true);
}

function canonicalUiTensions(tensions) {
    const order = {
        "9": 0,
        "11": 1,
        "13": 2,
        "b9": 3,
        "#9": 4,
        "b5": 5,
        "#5": 6,
        "#11": 7,
        "b13": 8
    };

    return [...new Set(tensions)].sort(function(left, right) {
        return (order[left] ?? 99) - (order[right] ?? 99);
    });
}

function parseModelTensions(rest) {
    const tensions = [];
    let remaining = rest.startsWith("add") ? rest.slice(3) : rest;
    const tensionPatterns = [
        ["13b5", ["13", "b5"]],
        ["13s11", ["13", "#11"]],
        ["13#11", ["13", "#11"]],
        ["9s11", ["9", "#11"]],
        ["9#11", ["9", "#11"]],
        ["9s5", ["9", "#5"]],
        ["9#5", ["9", "#5"]],
        ["11s5", ["11", "#5"]],
        ["11#5", ["11", "#5"]],
        ["13b9", ["13", "b9"]],
        ["13b", ["b13"]],
        ["b13", ["b13"]],
        ["11s", ["#11"]],
        ["s11", ["#11"]],
        ["#11", ["#11"]],
        ["s9", ["#9"]],
        ["9s", ["#9"]],
        ["#9", ["#9"]],
        ["b9", ["b9"]],
        ["s5", ["#5"]],
        ["5s", ["#5"]],
        ["#5", ["#5"]],
        ["b5", ["b5"]],
        ["13", ["13"]],
        ["11", ["11"]],
        ["9", ["9"]],
        ["6", ["13"]]
    ];

    let safety = 0;
    while (remaining.length > 0 && safety < 12) {
        safety += 1;
        const matched = tensionPatterns.find(function(pattern) {
            return remaining.startsWith(pattern[0]);
        });

        if (!matched) {
            return null;
        }

        tensions.push(...matched[1]);
        remaining = remaining.slice(matched[0].length);
    }

    return remaining.length === 0 ? canonicalUiTensions(tensions) : null;
}

function parseModelSuffix(suffix) {
    function parsedSlots(third, fifth, seventh, rest, initialTensions = []) {
        const tensions = parseModelTensions(rest);
        if (tensions === null) {
            return null;
        }
        return normalizeChord({
            root: "",
            third: third,
            fifth: fifth,
            seventh: seventh,
            tensions: [...initialTensions, ...tensions]
        });
    }

    if (suffix.startsWith("maj7sus2")) {
        return parsedSlots("sus2", "perfect", "maj7", suffix.slice(8));
    }
    if (suffix.startsWith("maj7sus4")) {
        return parsedSlots("sus4", "perfect", "maj7", suffix.slice(8));
    }
    if (suffix.startsWith("7sus2")) {
        return parsedSlots("sus2", "perfect", "min7", suffix.slice(5));
    }
    if (suffix.startsWith("7sus4")) {
        return parsedSlots("sus4", "perfect", "min7", suffix.slice(5));
    }
    if (suffix.startsWith("dim7")) {
        return parsedSlots("min", "dim", "none", suffix.slice(4), ["13"]);
    }
    if (suffix === "6") {
        return parsedSlots("maj", "perfect", "none", "", ["13"]);
    }
    if (suffix.startsWith("minmaj7")) {
        return parsedSlots("min", "perfect", "maj7", suffix.slice(7));
    }
    if (suffix.startsWith("mmaj7")) {
        return parsedSlots("min", "perfect", "maj7", suffix.slice(5));
    }
    if (suffix.startsWith("minmaj")) {
        return parsedSlots("min", "perfect", "maj7", suffix.slice(6));
    }
    if (suffix.startsWith("mmaj")) {
        return parsedSlots("min", "perfect", "maj7", suffix.slice(4));
    }

    let third = "maj";
    let fifth = "perfect";
    let seventh = "none";
    let rest = suffix;
    let matchedQualityPrefix = "";
    const qualityPatterns = [
        ["min7", {third: "min", fifth: "perfect", seventh: "min7"}],
        ["m7", {third: "min", fifth: "perfect", seventh: "min7"}],
        ["maj7", {third: "maj", fifth: "perfect", seventh: "maj7"}],
        ["sus2", {third: "sus2", fifth: "perfect", seventh: "none"}],
        ["sus4", {third: "sus4", fifth: "perfect", seventh: "none"}],
        ["no3rd", {third: "no3d", fifth: "perfect", seventh: "none"}],
        ["no3d", {third: "no3d", fifth: "perfect", seventh: "none"}],
        ["dim", {third: "min", fifth: "dim", seventh: "none"}],
        ["aug", {third: "maj", fifth: "aug", seventh: "none"}],
        ["min", {third: "min", fifth: "perfect", seventh: "none"}],
        ["maj", {third: "maj", fifth: "perfect", seventh: "none"}],
        ["m", {third: "min", fifth: "perfect", seventh: "none"}],
        ["7", {third: "maj", fifth: "perfect", seventh: "min7"}]
    ];

    for (const pattern of qualityPatterns) {
        const suffixText = pattern[0];
        const slots = pattern[1];

        if (rest.startsWith(suffixText)) {
            third = slots.third;
            fifth = slots.fifth;
            seventh = slots.seventh;
            matchedQualityPrefix = suffixText;
            rest = rest.slice(suffixText.length);
            break;
        }
    }

    const hasAddPrefix = rest.startsWith("add");
    if (hasAddPrefix) {
        rest = rest.slice(3);
    }

    if (!hasAddPrefix && rest === "6" && (third === "maj" || third === "min") && seventh === "none") {
        return parsedSlots(third, fifth, seventh, "", ["13"]);
    }

    if (
        third === "maj" &&
        seventh === "none" &&
        matchedQualityPrefix === "maj" &&
        !hasAddPrefix &&
        /^[0-9bs#]/.test(rest)
    ) {
        seventh = "maj7";
    }
    else if (third === "maj" && seventh === "none" && !hasAddPrefix && /^[0-9bs#]/.test(rest)) {
        seventh = "min7";
    }
    if (third === "min" && fifth === "perfect" && seventh === "none" && !hasAddPrefix && /^[0-9bs#]/.test(rest)) {
        seventh = "min7";
    }
    if ((third === "sus2" || third === "sus4") && seventh === "none" && rest.startsWith("maj7")) {
        seventh = "maj7";
        rest = rest.slice(4);
    }
    else if ((third === "sus2" || third === "sus4") && seventh === "none" && rest.startsWith("7")) {
        seventh = "min7";
        rest = rest.slice(1);
    }

    const tensions = parseModelTensions(rest);
    if (tensions === null) {
        return null;
    }

    return {
        third: third,
        fifth: fifth,
        seventh: seventh,
        tensions: tensions
    };
}

function fromModelChord(modelChord) {
    const token = String(modelChord || "").trim();
    if (!/^[A-G]/.test(token)) {
        return null;
    }

    const rootAliases = {
        "C#": "Db",
        "D#": "Eb",
        "G#": "Ab",
        "A#": "Bb",
        "Gb": "F#",
        "E#": "F",
        "B#": "C",
        "Fb": "E",
        "Cb": "B"
    };

    let root = token[0];
    let parsed = parseModelSuffix(token.slice(1));

    if (parsed === null) {
        const accidental = token[1];
        if (accidental === "s" || accidental === "b") {
            root += accidental === "s" ? "#" : "b";
            parsed = parseModelSuffix(token.slice(2));
        }
    }

    if (parsed === null) {
        return null;
    }

    root = rootAliases[root] || root;

    return normalizeChord({
        root: root,
        third: parsed.third,
        fifth: parsed.fifth,
        seventh: parsed.seventh,
        tensions: parsed.tensions
    });
}

function formatChord(chord){
    const displayLabel = chordLabelFromParts(chord, false);
    return displayLabel
        .replace("no3d", "no3rd")
        .replace("min", "m");
}

function splitChordDisplayLabel(chord) {
    const normalizedChord = normalizeChord(chord);
    const label = formatChord(normalizedChord);
    const root = normalizedChord.root || "";

    if (!root || label.length < 7 || !label.startsWith(root)) {
        return {
            label: label,
            root: null,
            suffix: null
        };
    }

    return {
        label: label,
        root: root,
        suffix: label.slice(root.length)
    };
}

// コード配列を一覧表示用の文字列へ変換する
function formatProgression(chords) {
    // 以前保存した文字列データには変換をかけない
    if (!Array.isArray(chords)) {
        return chords;
    }

    return chords.map(formatChord).join(" → ");
}

// 円の中では、コード本体とテンションを別の行として表示する
function setChordCellContent(button, chord) {
    button.textContent = "";

    const display = splitChordDisplayLabel(chord);
    const mainText = document.createElement("span");
    mainText.classList.add("chord-main-text");

    function createChordLine(className, text) {
        const line = document.createElement("span");
        const lineText = document.createElement("span");

        line.classList.add(className);
        lineText.classList.add("chord-line-text");
        lineText.textContent = text;
        line.appendChild(lineText);

        return line;
    }

    if (display.root !== null && display.suffix) {
        mainText.classList.add("is-split");

        mainText.appendChild(createChordLine("chord-root-text", display.root));
        mainText.appendChild(createChordLine("chord-suffix-text", display.suffix));
    }
    else {
        mainText.textContent = display.label;
    }

    button.appendChild(mainText);
}

// 文字調性
function fitChordText(button) {
    let fontSize = 40;

    button.style.fontSize = `${fontSize}px`;

    function textDoesNotFit() {
        const mainText = button.querySelector(".chord-main-text");
        const lineTexts = button.querySelectorAll(".chord-line-text");

        if (!button.clientWidth || !button.clientHeight || !mainText) {
            return false;
        }

        const availableWidth = button.clientWidth;
        const availableHeight = button.clientHeight;

        if (
            mainText.scrollWidth > availableWidth ||
            mainText.scrollHeight > availableHeight ||
            button.scrollWidth > button.clientWidth ||
            button.scrollHeight > button.clientHeight
        ) {
            return true;
        }

        return Array.from(lineTexts).some(function(lineText) {
            const parentLine = lineText.parentElement;
            return (
                parentLine &&
                parentLine.clientWidth > 0 &&
                lineText.scrollWidth > parentLine.clientWidth
            );
        });
    }

    // セル内の各行がはみ出している間、1pxずつ縮小
    while (textDoesNotFit() && fontSize > 11) {
        fontSize -= 1;
        button.style.fontSize = `${fontSize}px`;
    }
}

// テンション欄の見出しを、現在の選択内容に合わせる
function updateTensionSummary() {
    syncTensionChoiceButtons();

    if (selectedTensions.length === 0) {
        tension_summary.textContent = "Tension: none";
        return;
    }

    tension_summary.textContent =
        `Tension: ${selectedTensions.join(", ")}`;
}

// 編集欄の内容を、選択中セルとprogressionへ即座に反映する
function updateSelectedChordFromControls() {
    selectedRoot = root_select.value;
    selectedThird = third_select.value;
    selectedFifth = fifth_select.value;
    selectedSeventh = seventh_select.value;
    selectedTensions = [];

    tension_checkboxes.forEach(function(checkbox) {
        if (checkbox.checked) {
            selectedTensions.push(checkbox.value);
        }
    });

    const editedChord = {
        root: selectedRoot,
        third: selectedThird,
        fifth: selectedFifth,
        seventh: selectedSeventh,
        tensions: [...selectedTensions]
    };

    progression[selectedChordIndex] = normalizeChord(editedChord);

    const selectedButton = document.querySelector(
        `.position-chord[data-index="${selectedChordIndex}"]`
    );

    setChordCellContent(selectedButton, progression[selectedChordIndex]);
    fitChordText(selectedButton);
    updateTensionSummary();
    syncQualityPresets();
    updateMidiAvailability();

    console.log("更新後のコード進行:", progression);
}

// 選択したセルのデータを、プルダウンとチェックボックスへ反映する
function syncControlsWithSelectedChord() {
    const selectedChord = normalizeChord(progression[selectedChordIndex]);
    progression[selectedChordIndex] = selectedChord;

    selectedRoot = selectedChord.root;
    selectedThird = selectedChord.third;
    selectedFifth = selectedChord.fifth;
    selectedSeventh = selectedChord.seventh;
    selectedTensions = [...selectedChord.tensions];

    root_select.value = selectedRoot;
    third_select.value = selectedThird;
    fifth_select.value = selectedFifth;
    seventh_select.value = selectedSeventh;
    slot_choice_selects.forEach(syncSelectChoiceButtons);

    tension_checkboxes.forEach(function(checkbox) {
        checkbox.checked = selectedTensions.includes(checkbox.value);
    });

    updateTensionSummary();
    syncQualityPresets();
}

// 最新の推薦リクエストを識別する番号
// セルを素早く切り替えた場合、古い応答を表示しないために使う
let recommendationRequestId = 0;

// 現在表示中の推薦セルを消し、古いリクエストを無効にする
function clearFloatingRecommendations() {
    recommendationRequestId += 1;

    document
        .querySelectorAll(".floating-recommendations")
        .forEach(function(recommendations) {
            recommendations.remove();
        });
}

// 推薦コードを選択中の大きいセルへ反映する
function applyRecommendedChord(recommendedChord) {
    const appliedChord = normalizeChord(recommendedChord);

    progression[selectedChordIndex] = appliedChord;

    const selectedCell = chordTrack.querySelector(
        `.position-chord[data-index="${selectedChordIndex}"]`
    );

    setChordCellContent(selectedCell, appliedChord);
    fitChordText(selectedCell);
    syncControlsWithSelectedChord();

    console.log("推薦コードを反映しました:", appliedChord);
}

// 選択位置より左側のコードを使って、仮の次コード推薦を表示する
function shuffleCopy(items) {
    const shuffledItems = [...items];

    for (let index = shuffledItems.length - 1; index > 0; index -= 1) {
        const swapIndex = Math.floor(Math.random() * (index + 1));
        const currentItem = shuffledItems[index];
        shuffledItems[index] = shuffledItems[swapIndex];
        shuffledItems[swapIndex] = currentItem;
    }

    return shuffledItems;
}

function recommendationEndRankForAdventure() {
    const adventure = Math.min(Math.max(Number(gamma_slider.value) || 0, 0), 1);
    return Math.round(10 + adventure * 90);
}

function pickRecommendationsForDisplay(recommendations, options) {
    const startRank = Math.max(1, Number(options.startRank) || 1);
    const endRank = Math.max(startRank, Number(options.endRank) || 3);
    const displayCount = Math.max(1, Number(options.displayCount) || 3);
    const rankedRecommendations = recommendations.map(function(item, index) {
        return Object.assign({}, item, {
            sourceRank: item.original_rank || index + 1
        });
    });
    const sourceItems = rankedRecommendations.slice(startRank - 1, endRank);
    const displayItems = options.shuffle ? shuffleCopy(sourceItems) : sourceItems;

    return displayItems.slice(0, displayCount);
}

function loadRecommendations(options = {}) {
    if (!options || (typeof Event !== "undefined" && options instanceof Event)) {
        options = {};
    }

    const startRank = Math.max(1, Number(options.startRank) || 1);
    const endRank = Math.max(startRank, Number(options.endRank) || 3);
    const displayCount = Math.max(1, Number(options.displayCount) || 3);
    const recommendationOptions = {
        startRank: startRank,
        endRank: endRank,
        displayCount: displayCount,
        shuffle: options.shuffle === undefined ? false : Boolean(options.shuffle)
    };
    const requestTopK = endRank;

    clearFloatingRecommendations();
    const requestId = recommendationRequestId;

    const selectedCell = chordTrack.querySelector(
        `.position-chord[data-index="${selectedChordIndex}"]`
    );

    if (!selectedCell) {
        return;
    }

    const cellSlot = selectedCell.closest(".cell-slot");
    const recommendationBox = document.createElement("div");

    recommendationBox.classList.add("floating-recommendations");
    recommendationBox.classList.add("is-loading");
    recommendationBox.setAttribute("aria-live", "polite");
    recommendationBox.textContent = "…";
    cellSlot.appendChild(recommendationBox);

    // 全体のコード列と選択位置を送る。
    // next-chord baselineは左側文脈だけを使い、replacement rerankは右隣のpitchも参照する。
    fetch("http://localhost:8000/recommend", {
        method: "POST",
        headers: {
            "Content-Type": "application/json"
        },
        body: JSON.stringify({
            chords: progression,
            selected_index: selectedChordIndex,
            top_k: requestTopK,
            model_id: model_select.value,
            gamma: Number(gamma_slider.value),
            min_frequency: 0,
            root_filter: recommend_root_select.value || null
        })
    })
    .then(function(response) {
        if (!response.ok) {
            throw new Error("推薦の取得に失敗しました");
        }

        return response.json();
    })
    .then(function(data) {
        // この通信中に別セルが選ばれていたら、古い結果は表示しない
        if (
            requestId !== recommendationRequestId ||
            !recommendationBox.isConnected
        ) {
            return;
        }

        recommendationBox.classList.remove("is-loading");
        recommendationBox.textContent = "";
        const warningText = Array.isArray(data.warnings) && data.warnings.length > 0
            ? data.warnings.join("\n")
            : null;
        const rangeText = recommendationOptions.shuffle
            ? `rank ${startRank}-${endRank} random`
            : null;
        const displayRecommendations = pickRecommendationsForDisplay(
            data.recommendations,
            recommendationOptions
        );

        if (recommendationOptions.shuffle) {
            recommendationBox.classList.add("is-shuffled");
        }

        recommendationBox.title = [rangeText, warningText].filter(Boolean).join("\n");

        if (displayRecommendations.length === 0) {
            recommendationBox.classList.add("has-error");
            recommendationBox.textContent = "候補なし";
            return;
        }

        displayRecommendations.forEach(function(item) {
            const recommendationCell = document.createElement("button");
            const percentage = (item.probability * 100).toFixed(1);
            const parsedChord = fromModelChord(item.chord);
            const scoreText = item.score === undefined
                ? ""
                : ` / score ${(item.score * 100).toFixed(0)}`;
            const rankText = item.sourceRank === undefined
                ? null
                : `rank ${item.sourceRank}`;

            recommendationCell.type = "button";
            recommendationCell.classList.add("floating-recommendation-cell");

            if (parsedChord === null) {
                recommendationCell.textContent = item.chord;
                recommendationCell.title =
                    `${percentage}%${scoreText}・現在の編集形式では適用できません`;
                recommendationCell.disabled = true;
            }
            else {
                recommendationCell.textContent = formatChord(parsedChord);
                recommendationCell.title = [
                    rankText,
                    `${percentage}%${scoreText}`,
                    item.context_score === null || item.context_score === undefined
                        ? null
                        : `context ${(item.context_score * 100).toFixed(0)}`,
                    item.pitch_score === null || item.pitch_score === undefined
                        ? null
                        : `pitch ${(item.pitch_score * 100).toFixed(0)}`,
                    item.rarity_score === null || item.rarity_score === undefined
                        ? null
                        : `rarity ${(item.rarity_score * 100).toFixed(0)}`,
                    "クリックして適用"
                ].filter(Boolean).join("・");

                recommendationCell.addEventListener("click", function() {
                    applyRecommendedChord(parsedChord);
                });
            }

            recommendationBox.appendChild(recommendationCell);
        });
    })
    .catch(function(error) {
        if (
            requestId !== recommendationRequestId ||
            !recommendationBox.isConnected
        ) {
            return;
        }

        console.error(error);
        recommendationBox.classList.remove("is-loading");
        recommendationBox.classList.add("has-error");
        recommendationBox.textContent = "取得失敗";
    });
}

// nullなら新規作成、数字ならそのIDの保存データを編集中
let editingProgressionId = null;

const save_btn = document.getElementById("save-btn");
const titleInput = document.getElementById("title-input");
const saveStatus = document.getElementById("save-status");

function setSaveStatus(message, type = "") {
    if (!saveStatus) {
        return;
    }

    saveStatus.textContent = message;
    saveStatus.classList.remove("is-success", "is-warning", "is-error");

    if (message && type) {
        saveStatus.classList.add(`is-${type}`);
    }
}

// ===== MIDI書き出し =====
// 「MIDI」欄（編集画面）や一覧の「MIDI」ボタン（ホーム）をDAWへドラッグすると、
// 1コード＝1小節の .mid ファイルが置かれる
// - アプリ（main.py）内：Python側でWindowsのドラッグ機能を使い、本物のファイルとして渡す
// - 普通のブラウザ：ブラウザのしくみ（DownloadURL）でAPI（/midi）のファイルを渡す
const MIDI_API_BASE = "http://localhost:8000";
const midiDragArea = document.getElementById("midi-drag-area");
const midiSaveButton = document.getElementById("midi-save-btn");
const midiStatus = document.getElementById("midi-status");
let midiStatusTimer = null;

// 編集画面の「MIDI」欄の右に結果を表示する
function setMidiStatus(message, isError = false) {
    clearTimeout(midiStatusTimer);
    midiStatus.textContent = message;
    midiStatus.title = message;
    midiStatus.classList.toggle("is-error", isError);

    if (message) {
        midiStatusTimer = setTimeout(function() {
            midiStatus.textContent = "";
            midiStatus.title = "";
        }, 6000);
    }
}

// 書き出す内容をまとめる
// 末尾の空セルは書き出さない（途中の空セルは1小節の休符になる）
// ボイシング（stack：積み上げ / close：高さをそろえる / smooth：なめらかにつなぐ / open：広げる）と音域。
// localStorage に覚えて、ホームの一覧の MIDI にも使う
const VOICING_STORAGE_KEY = "chordeley-voicing";
const REGISTER_STORAGE_KEY = "chordeley-register";
const VOICING_MESSAGES = {
    stack: "ルートから積んで書き出します",
    close: "高さをそろえて書き出します",
    smooth: "前のコードからなめらかにつないで書き出します",
    open: "広げて書き出します"
};
const REGISTER_NAMES = { 48: "C2〜B2", 60: "C3〜B3", 72: "C4〜B4" };
const voicingSelect = document.getElementById("voicing-select");
const registerSelect = document.getElementById("register-select");

function currentVoicing() {
    return VOICING_MESSAGES[voicingSelect.value] ? voicingSelect.value : "stack";
}

// 和音を置く1オクターブの一番下の音（48・60・72）。既定は 60（C3〜B3）
function currentRegister() {
    const value = Number(registerSelect.value);
    return REGISTER_NAMES[value] ? value : 60;
}

try {
    const savedVoicing = localStorage.getItem(VOICING_STORAGE_KEY);
    if (VOICING_MESSAGES[savedVoicing]) {
        voicingSelect.value = savedVoicing;
    }
    const savedRegister = localStorage.getItem(REGISTER_STORAGE_KEY);
    if (REGISTER_NAMES[Number(savedRegister)]) {
        registerSelect.value = savedRegister;
    }
} catch (error) {
    // 保存できない環境では毎回「積み上げ」「C3〜B3」から
}
voicingSelect.addEventListener("change", function() {
    try {
        localStorage.setItem(VOICING_STORAGE_KEY, currentVoicing());
    } catch (error) {
        // 保存できなくても、この画面では切り替わる
    }
    setMidiStatus(VOICING_MESSAGES[currentVoicing()]);
});
registerSelect.addEventListener("change", function() {
    try {
        localStorage.setItem(REGISTER_STORAGE_KEY, String(currentRegister()));
    } catch (error) {
        // 保存できなくても、この画面では切り替わる
    }
    setMidiStatus(`和音を ${REGISTER_NAMES[currentRegister()]} に置いて書き出します`);
});

// ベース音（ルートを一番下に足す）。オン・オフを localStorage に覚える
const BASS_STORAGE_KEY = "chordeley-bass";
const bassToggle = document.getElementById("bass-toggle");

try {
    bassToggle.checked = localStorage.getItem(BASS_STORAGE_KEY) === "on";
} catch (error) {
    // 保存できない環境では毎回オフから
}
bassToggle.addEventListener("change", function() {
    try {
        localStorage.setItem(BASS_STORAGE_KEY, bassToggle.checked ? "on" : "off");
    } catch (error) {
        // 保存できなくても、この画面では切り替わる
    }
    setMidiStatus(bassToggle.checked ? "ルートを一番下に足して書き出します" : "ベース音を足さずに書き出します");
});

function buildMidiPayload(title, chords) {
    const normalizedChords = Array.isArray(chords) ? chords.map(normalizeChord) : [];

    while (normalizedChords.length > 0 && !normalizedChords[normalizedChords.length - 1].root) {
        normalizedChords.pop();
    }

    return {
        title: (title || "").trim(),
        chords: normalizedChords,
        voicing: currentVoicing(),
        register: currentRegister(),
        bass: bassToggle.checked
    };
}

function editorMidiPayload() {
    return buildMidiPayload(titleInput.textContent, progression);
}

// ファイル名に使えない文字（\ / : * ? " < > |）を除く
function midiFileName(title) {
    const cleaned = (title || "")
        .replace(/[\\/:*?"<>|\u0000-\u001f]/g, "")
        .trim()
        .replace(/\.+$/, "");

    return `${(cleaned || "Chordeley").slice(0, 80)}.mid`;
}

// 日本語を含む文字列を、URLに入れられるBase64（- と _ を使う形）にする
function toUrlSafeBase64(text) {
    const bytes = new TextEncoder().encode(text);
    let binary = "";

    bytes.forEach(function(byte) {
        binary += String.fromCharCode(byte);
    });

    return btoa(binary)
        .replace(/\+/g, "-")
        .replace(/\//g, "_")
        .replace(/=+$/, "");
}

function hasNativeMidiDrag() {
    return Boolean(
        window.pywebview &&
        window.pywebview.api &&
        typeof window.pywebview.api.start_midi_drag === "function"
    );
}

/*
  ドラッグ開始時の共通処理
  event    : dragstart のイベント
  payload  : buildMidiPayload の結果
  source   : ドラッグしている要素（ドラッグ中の見た目を付ける）
  report   : 結果を表示する関数 report(メッセージ, エラーかどうか)
*/
function beginMidiDrag(event, payload, source, report) {
    if (payload.chords.length === 0) {
        event.preventDefault();
        report("書き出すコードがありません", true);
        return;
    }

    if (hasNativeMidiDrag()) {
        event.preventDefault();
        source.classList.add("is-dragging");
        report(`${payload.chords.length}小節のMIDIをドラッグ中`);

        window.pywebview.api.start_midi_drag(payload)
            .then(function(result) {
                if (!result || !result.ok) {
                    const reason = result && result.reason ? result.reason : "不明なエラー";
                    console.error("MIDIドラッグ失敗:", reason);
                    report(`ドラッグできませんでした（${reason}）`, true);
                    return;
                }

                report(result.dropped ? "MIDIを渡しました" : "ドラッグを取り消しました");
            })
            .catch(function(error) {
                console.error(error);
                report("ドラッグできませんでした", true);
            })
            .finally(function() {
                source.classList.remove("is-dragging");
            });
        return;
    }

    const url = `${MIDI_API_BASE}/midi?data=${toUrlSafeBase64(JSON.stringify(payload))}`;

    event.dataTransfer.effectAllowed = "copy";
    // 形式：「種類:ファイル名:URL」
    event.dataTransfer.setData("DownloadURL", `audio/midi:${midiFileName(payload.title)}:${url}`);

    source.classList.add("is-dragging");
    report(`${payload.chords.length}小節のMIDIをドラッグ中`);
}

function endMidiDrag(source) {
    // アプリ内のドラッグはPython側の完了時に外す
    if (!hasNativeMidiDrag()) {
        source.classList.remove("is-dragging");
    }
}

// コードが1つもないときは「MIDI」欄を薄くしてドラッグできなくする
// （読み込み順に左右されないよう、要素はその都度取得する）
function updateMidiAvailability() {
    const dragArea = document.getElementById("midi-drag-area");
    if (!dragArea || typeof titleInput === "undefined") {
        return;
    }

    const hasChord = progression.some(function(chord) {
        return Boolean(normalizeChord(chord).root);
    });
    dragArea.classList.toggle("is-disabled", !hasChord);
    dragArea.draggable = hasChord;
}

midiDragArea.addEventListener("dragstart", function(event) {
    beginMidiDrag(event, editorMidiPayload(), midiDragArea, setMidiStatus);
});

midiDragArea.addEventListener("dragend", function() {
    endMidiDrag(midiDragArea);
});

// ドラッグが効かない環境向け：ダウンロードフォルダへ保存する
function saveMidiFile(payload, report) {
    if (payload.chords.length === 0) {
        report("書き出すコードがありません", true);
        return;
    }

    fetch(`${MIDI_API_BASE}/midi/save`, {
        method: "POST",
        headers: {"Content-Type": "application/json"},
        body: JSON.stringify(payload)
    })
    .then(function(response) {
        if (!response.ok) {
            throw new Error("MIDIの保存に失敗しました");
        }
        return response.json();
    })
    .then(function(data) {
        report(`保存しました：${data.path}`);
    })
    .catch(function(error) {
        console.error(error);
        report("MIDIを保存できませんでした", true);
    });
}

midiSaveButton.addEventListener("click", function() {
    saveMidiFile(editorMidiPayload(), setMidiStatus);
});

// タイトル欄でEnterを押したら、改行せずに編集を終える
titleInput.addEventListener("keydown", function(event) {
    if (event.key === "Enter") {
        event.preventDefault();
        titleInput.blur();
    }
});

save_btn.addEventListener("click",function(){
    setSaveStatus("");

    const blankPositions = progression
        .map(function(chord, index) {
            return isBlankChord(chord) ? index + 1 : null;
        })
        .filter(function(position) {
            return position !== null;
        });

    if (blankPositions.length > 0) {
        setSaveStatus(
            `空白コードがあるため保存できません。${blankPositions.join(", ")}番目のコードを入力してください。`,
            "warning"
        );
        return;
    }

    const isUpdating = editingProgressionId !== null;
    const saveUrl = isUpdating
        ? `http://localhost:8000/progressions/${editingProgressionId}`
        : "http://localhost:8000/save";
    const saveMethod = isUpdating ? "PUT" : "POST";

    fetch(saveUrl, {
        method: saveMethod,
        headers: {"Content-Type": "application/json"},
        body: JSON.stringify({
            title: titleInput.textContent.trim(),
            chords: progression.map(normalizeChord),
            key_root: document.getElementById("key-input").value,
            memo: document.getElementById("memo-input").value,
            tags: document.getElementById("tags-input").value
        })
    })
    .then(function (response) {
        if (!response.ok) {
            throw new Error("保存に失敗しました");
        }

        return response.json();
    })
    .then(function (data) {
        // 新規保存時は、APIから返されたIDを以後の上書き保存に使う
        editingProgressionId = data.id;
        save_btn.textContent = "変更を保存";

        loadProgressions();
        setSaveStatus(
            isUpdating
                ? "保存ができました。上書き保存しました。"
                : "保存ができました。",
            "success"
        );
    })
    .catch(function (error) {
        console.error(error);
        setSaveStatus("コード進行を保存できませんでした。", "error");
    });
});

// 保存済みデータを編集画面へ読み込む
function openProgressionForEditing(item) {
    // 旧形式の表示文字列からは、root・quality・tensionsを復元できない
    if (!Array.isArray(item.chords)) {
        alert("このデータは旧形式のため、現在は編集できません");
        return;
    }

    editingProgressionId = item.id;

    // 保存済みデータとは別の配列として複製してから編集する
    progression = item.chords.map(normalizeChord);

    if (progression.length === 0) {
        progression.push(blankChord());
    }

    selectedChordIndex = 0;

    titleInput.textContent = item.title;
    document.getElementById("key-input").value = item.key_root || "";
    document.getElementById("memo-input").value = item.memo || "";
    document.getElementById("tags-input").value = item.tags || "";

    save_btn.textContent = "変更を保存";
    setSaveStatus("");
    document.getElementById("home").style.display = "none";
    document.getElementById("edit-page").style.display = "block";

    renderProgression();
    loadRecommendations();
}

// 新規作成用の空の編集画面を準備する
function openNewProgressionEditor() {
    editingProgressionId = null;
    progression = [blankChord()];
    selectedChordIndex = 0;

    titleInput.textContent = "";
    document.getElementById("key-input").value = "";
    document.getElementById("memo-input").value = "";
    document.getElementById("tags-input").value = "";

    save_btn.textContent = "コード進行を保存";
    setSaveStatus("");
    document.getElementById("home").style.display = "none";
    document.getElementById("edit-page").style.display = "block";

    renderProgression();
    loadRecommendations();
}

// ホーム画面のタイトル下に、MIDIの結果を表示する
let homeMidiStatusTimer = null;

function setHomeMidiStatus(message, isError = false) {
    const status = document.getElementById("home-midi-status");
    clearTimeout(homeMidiStatusTimer);
    status.textContent = message;
    status.classList.toggle("is-error", isError);

    if (message) {
        homeMidiStatusTimer = setTimeout(function() {
            status.textContent = "";
        }, 6000);
    }
}

function loadProgressions(){
    document.getElementById("saved-list").innerHTML = "";
    fetch("http://localhost:8000/progressions")
        .then(function(response) {
            return response.json();  // JSON文字列 → JS オブジェクトに変換
        })
        .then(function(data) {
            data.forEach(function(item){
                const progressionText = formatProgression(item.chords);

                document.getElementById("saved-list").innerHTML += 
                `<tr>
                    <td class="table-data">${item.title}</td>
                    <td class="table-data">${progressionText}</td>
                    <td class="table-data">${item.key_root}</td>
                    <td class="table-data">${item.created_at}</td>
                    <td class="table-data">
                        <div class="action-buttons">
                            <button type="button" class="midi-row-btn" data-id="${item.id}" draggable="${Array.isArray(item.chords)}" title="DAWへドラッグ（1コード＝1小節）">♪ MIDI</button>
                            <button type="button" class="edit-progression-btn" data-id="${item.id}">✎ 編集</button>
                            <button type="button" class="delete-btn" data-id="${item.id}" aria-label="削除">🗑️</button>
                        </div>
                    </td>
                </tr>`
            });

                document.querySelectorAll(".edit-progression-btn").forEach(function(btn){
                btn.addEventListener("click",function(){
                    const id = Number(btn.dataset.id);
                    const selectedItem = data.find(function(item) {
                        return item.id === id;
                    });

                    openProgressionForEditing(selectedItem);
                });
            });

                // 一覧の「MIDI」ボタン：その行の進行をDAWへドラッグする
                document.querySelectorAll(".midi-row-btn").forEach(function(btn){
                    const id = Number(btn.dataset.id);
                    const rowItem = data.find(function(item) {
                        return item.id === id;
                    });

                    if (!Array.isArray(rowItem.chords)) {
                        btn.disabled = true;
                        btn.title = "旧形式のデータのため書き出せません";
                        return;
                    }

                    btn.addEventListener("dragstart", function(event) {
                        beginMidiDrag(
                            event,
                            buildMidiPayload(rowItem.title, rowItem.chords),
                            btn,
                            function(message, isError) {
                                const label = rowItem.title || "無題";
                                setHomeMidiStatus(`${label}：${message}`, isError);
                            }
                        );
                    });

                    btn.addEventListener("dragend", function() {
                        endMidiDrag(btn);
                    });

                    // クリックしたときは使い方を案内する
                    btn.addEventListener("click", function() {
                        setHomeMidiStatus("「♪ MIDI」ボタンをDAWのトラック欄へドラッグしてください");
                    });
                });

                document.querySelectorAll(".delete-btn").forEach(function(btn){
                btn.addEventListener("click",function(){
                    const id = Number(btn.dataset.id);
                    fetch(`http://localhost:8000/progressions/${id}`, {
                        method: "DELETE"
                    }).then(function() {
                        if (editingProgressionId === id) {
                            editingProgressionId = null;
                            save_btn.textContent = "コード進行を保存";
                        }

                        loadProgressions();  // 一覧を再読み込み
                    });
                });
            });
        });
}

document.getElementById("back-btn").addEventListener("click", function () {
    clearFloatingRecommendations();
    document.getElementById("edit-page").style.display = "none";
    document.getElementById("home").style.display = "flex";
});

loadProgressions();
//進行追加ボタンが押されたとき、ページを遷移する
document.getElementById("add").addEventListener("click",function(){
    openNewProgressionEditor();
});



// ===== コードセルの管理 ======

// = コード表示位置の取得 =
const chordTrack = document.getElementById("chord-track");

// = 選択されている位置インデックス（初期値0） =
let selectedChordIndex = 0; 

// === コードセルの追加関数 ===
// insertIndex: 挿入インデックス
function insertCell(insertIndex) {
    // ダミー要素
    const newChord = blankChord();

    // 配列のinsertIndex番目にダミーコードを挿入
    // .splice(挿入インデックス番号, 既存要素の削除T/F, 要素)
    progression.splice(insertIndex, 0, newChord);

    // 追加位置を選択位置にする
    selectedChordIndex = insertIndex;

    // 配列をもっかい読み込んで、セルを作り直す
    renderProgression(insertIndex);
    loadRecommendations();

    console.log("セルを追加しました:", progression);
}

// === セル追加ボタンの作成 ===
// 押したときに追加されるインデックス番号を渡してあげてください
// insertIndex: その挿入ボタンを押したときの挿入位置
function createInsertButton(insertIndex){
    // <button></button>
    const insertButton = document.createElement("button");

    // <button　type="button" class="insert-cell-btn" data-insert-index = insertIndex>+</button>
    insertButton.type = "button";
    insertButton.classList.add("insert-cell-btn");
    insertButton.dataset.insertIndex = insertIndex;
    insertButton.textContent = "＋";
    
    insertButton.addEventListener("click", function() {
        insertCell(insertIndex);
    });

    return insertButton;
}

// === セル同士をつなぐ線を作る関数 ===
function createConnector() {
    // <span></span>
    const connector = document.createElement("span");

    // <span class="chord-connector">-</span>
    connector.classList.add("chord-connector");
    connector.textContent = "―";

    return connector;
}

// 現在実行中のスクロールアニメーション番号(?)
const CENTER_SCROLL_DURATION = 500;

let trackScrollAnimationId = null;

// === 進行度をイージング単位に変換 ===
// progress: アニメーションの進行度
// 進行度0.5までゆっくり、その後は一気に進んで最後付近でゆっくり→シグモイドっぽい感じ
function easeInOutCubic(progress){
    if(progress < 0.5){
        return 4 * progress * progress * progress;
    }

    return 1 - Math.pow(-2 * progress + 2, 3) / 2;
}

// === 実行中の独自スクロールを止める関数 ===
// ほとんどないが、移動中に移動が入ったときに発動
function stopTrackScrollAnimation() {
    if (trackScrollAnimationId !== null) {
        cancelAnimationFrame(trackScrollAnimationId);
        trackScrollAnimationId = null;
    }
}

// === 指定位置まで作ったイージング関数のタイムラインで移動 === 
//targetLeft: スクロールの目的位置、（おそらく）予測関数で計算
// duration: ミリ秒
// animateTrackScroll(500, 1500);で、「500pxの位置まで1500msかけて移動する」
function animateTrackScroll(targetLeft, duration = 1000) {
    // 以前のスクロールが残っていれば止める
    stopTrackScrollAnimation();

    // 現在のスクロール量
    const startLeft = chordTrack.scrollLeft;
    // 目的位置と現在のスクロール量の距離（総移動フレーム）
    const distance = targetLeft - startLeft;
    // 現在時刻
    const startTime = performance.now();

    // 実際に動かすパーツ
    // currentTimeは現在時刻（再起関数的な感じだが、requestAnimationFrame(move)は、描画後、実行（再描画）って感じなので、時間を考慮できているというイメージ）
    function move(currentTime) {
        // 経過時間から進行度を計測
        const elapsedTime = currentTime - startTime;
        const progress = Math.min(elapsedTime / duration, 1);

        // イージングを適用した進行度
        const easedProgress = easeInOutCubic(progress);

        // 現在フレームのイージングを書けた進行度単位のスクロール位置
        chordTrack.scrollLeft = startLeft + distance * easedProgress;

        // 再起関数
        if (progress < 1) {
            trackScrollAnimationId =
                requestAnimationFrame(move);
        } else {
            trackScrollAnimationId = null;
        }
    }

    trackScrollAnimationId = requestAnimationFrame(move);
}

// === 選択中のコード円を中央に表示する関数 ===
function centerChord(button,duration = CENTER_SCROLL_DURATION){
    // かぶったら止める
    stopTrackScrollAnimation();

    const trackRect = chordTrack.getBoundingClientRect();
    // ボタンの位置と大きさを取得
    const buttonRect = button.getBoundingClientRect();

    // 現在のボタンの中心位置との差を計算
    // [ボタンの中心位置（ボタンの左端の位置 + 横幅の半分）] - [編集画面の中心位置（編集画面の左端の位置 + 横幅の半分）]
    const centerDifference = buttonRect.left + buttonRect.width / 2 - (trackRect.left + trackRect.width / 2);
    
    // 行きたいスクロール位置
    const targetScrollLeft = chordTrack.scrollLeft + centerDifference;

    // durationが0ならアニメーションせず即座に移動
    if (duration === 0) {
        stopTrackScrollAnimation();
        chordTrack.scrollLeft = targetScrollLeft;
        return;
    }

    // 独自のイージングで中央へ移動
    animateTrackScroll(targetScrollLeft,duration);
}

// === 選択位置を変更する関数  ===
// ボタンが押されたときに反応、インデックスは格納されている
function selectCell(index){
    // 選択位置の更新
    selectedChordIndex = index;

    // すべてのセル
    const cells = chordTrack.querySelectorAll(".position-chord");
    
    // から、選択中のタグを外す
    cells.forEach(function(cell) {cell.classList.remove("is-current");});
    
    // 新しく選択するセル
    const selectedCell =chordTrack.querySelector(`.position-chord[data-index="${index}"]`);
    
    // 選択classを付ける
    selectedCell.classList.add("is-current");

    // 選択したセルの内容を編集欄へ表示
    syncControlsWithSelectedChord();

    // 選択したセルを中央へ移動
    centerChord(selectedCell);
    loadRecommendations();
    
    console.log("選択中の位置:", index);
}

// === 追加中のセル用中心移動関数 ===
// 推移位置を計算してそこに移動する
// buttonは、追加予定のボタン（表示されてなくても、オブジェクトとしては存在しているため、それ自体のサイズとかを計算に用いている。）
function centerEnteringChord(button) {
    // buttonを包んでいる外箱を取得
    // closestは、親方向にさかのぼる
    //  <div class="cell-slot">
    //      <button class="position-chord"></button>
    //  </div>
    const cellSlot = button.closest(".cell-slot");

    // 外箱が見つからなければ通常の中央移動を使う
    if (!cellSlot) {
        centerChord(button);
        return;
    }

    // コード表示欄と外箱の現在位置と大きさを取得
    const trackRect = chordTrack.getBoundingClientRect();
    const slotRect = cellSlot.getBoundingClientRect();

    // CSSの--chord-widthを取得
    const trackStyle = getComputedStyle(chordTrack); // chordTrack内にある→chordTrackはコード編集関連関数の最初の方で作っている
    const chordWidthText = trackStyle.getPropertyValue("--chord-width");

    // "132px"から数値の132だけを取り出す
    const chordWidth = parseFloat(chordWidthText);

    // 外箱が完全に広がったあとのセル中心を予測
    const predictedCellCenter = slotRect.left + chordWidth / 2;

    // コード表示欄の中心
    const trackCenter = trackRect.left + trackRect.width / 2;

    // 予測したセル中心と、表示欄中心との差
    const centerDifference = predictedCellCenter - trackCenter;

    // 予測移動先スクロール量
    // 現在位置（chordTrack.scrollLeft）から予測位置へ必要なピクセル加算量（+ centerDifference）
    const targetScrollLeft = chordTrack.scrollLeft + centerDifference;

    // 作ったイージング付きスクロール関数
    animateTrackScroll(targetScrollLeft,CENTER_SCROLL_DURATION);
}

// === progression配列を読み込み、セルを作る関数 ===
// enteringIndex: 追加されるセルのインデックス
// セルが追加されたときも再読み込みされる
function renderProgression(enteringIndex = null){
    updateMidiAvailability();

    // 再描画前の視点を保存する
    const scrollLeftBeforeRender = chordTrack.scrollLeft;

    // 現在表示されているセルをすべて消す
    // chordTrack内のHTMLを全部消す
    chordTrack.innerHTML = "";

    // 先頭へ追加するための＋ボタン
    chordTrack.appendChild(createInsertButton(0));
    
    // progressionの各要素について
    // 配列に.forEach(function(変数名1,変数名2,変数3){...})で、(変数名1=要素,変数名2=インデックス,変数3=配列そのもの)ってなる。
    progression.forEach(function(chord,index){
        // コード単位をまとめる箱
        const chordSegment = document.createElement("div");

        chordSegment.classList.add("chord-segment");
        chordSegment.dataset.index = index;

        //  - ←これやな
        // 左側
        const leftConnector = createConnector();

        // セルの配置スペースを管理する外箱
        const cellSlot = document.createElement("div");
        cellSlot.classList.add("cell-slot");

        // セルをつくる
        //<button></button>
        const cell = document.createElement("button");

        // 属性付与　天剣授与
        // <button type="button"></button>
        cell.type = "button";
        // <button type="button" class="position-chord"></button>
        cell.classList.add("position-chord");

        // 配列上の位置を格納
        // (HTML要素).dataset.(名前)で、そのHTML要素にデータを格納できる data-なんちゃら で、なんでもつけれる。大文字はハイフンになる（例：dataset.chordName → data-chord-name）
        // <button type="button" class="position-chord" data-index="2"></button>
        cell.dataset.index = index;

        // コード情報を文字列にして格納
        //<button type="button" class="position-chord" data-index="2">（変換後のコード　例：Am）</button>
        setChordCellContent(cell, chord);

        // 選択中のセルにクラスを追加（デフォルトは0でよさそう？）
        if (index === selectedChordIndex) {
            cell.classList.add("is-current");
        }  

        // 追加されたセルがある場合、アニメーション用のクラスを付ける
        if (index === enteringIndex) {
            // <div class="cell-slot is-inserting"></div>
            cellSlot.classList.add("is-inserting");
            cellSlot.addEventListener("animationend", function(event) {
                if (event.animationName !== "open-cell-space") {
                    return;
                }
                // アニメーション用クラスを外す
                cellSlot.classList.remove("is-inserting");
                // 最終状態の実際の位置で、ずれを完全に修正
                centerChord(cell, CENTER_SCROLL_DURATION);
            });
        }

        // 作成したセルにクリック処理を付ける
        cell.addEventListener("click", function() {
            selectCell(index);
        });


        // セルをコード表示欄へ追加
        // <div class="cell-slot">
        //    <button class="position-chord (is-current)"></button>
        // </div>
        cellSlot.appendChild(cell);
        chordTrack.appendChild(cellSlot);
        // セルの右側に-と＋ボタンを追加
        const rightConnector = createConnector();
        const rightInsertButton = createInsertButton(index + 1);

        // 円をcell-slotへ入れる
        cellSlot.appendChild(cell);
        // 4要素をchord-segmentへ入れる
        chordSegment.appendChild(leftConnector);
        chordSegment.appendChild(cellSlot);
        chordSegment.appendChild(rightConnector);
        chordSegment.appendChild(rightInsertButton);

        // 完成したsegmentを表示欄へ入れる
        chordTrack.appendChild(chordSegment);

        // 画面へ追加したあとの実際のセル幅に合わせて文字を縮小
        fitChordText(cell);

    });

    // innerHTMLで0へ戻った視点を、再描画前の位置へ戻す
    chordTrack.scrollLeft = scrollLeftBeforeRender;

    // 選択中セルを中央へ
    const startCell = document.querySelector(`button[data-index="${selectedChordIndex}"]`);
    // 今の設定だとnullになるケースはないかも？おまじない
    if (startCell) {
        // 新しいセルを生成しないで読み込む場合→選択中のセル番号を中央へ
        if(enteringIndex === null){
            centerChord(startCell);
        } 
        // 新しいセルを生成する場合、中心への視点移動を実行
        else {
            centerEnteringChord(startCell);
        }
    }

    // 追加・削除・初期表示後の選択セルを編集欄へ反映
    syncControlsWithSelectedChord();

    requestAnimationFrame(function() {
        chordTrack
            .querySelectorAll(".position-chord")
            .forEach(fitChordText);
    });
}

// コードが1つもなければ、空白セルを1つ追加する
// 初期インデックス番号を0にする
if (progression.length === 0) {
    progression.push(blankChord());

    selectedChordIndex = 0;
}

// 最初のセル表示を作る（初期読み込み時に実行）
renderProgression();

// 現在進行中の削除を、即座に完了させるための関数
// nullは「現在は削除中ではない」という意味
let activeRemovalFinisher = null;

// === セルの削除ボタン用関数 ===
function deleteSelectedCell(){
    // 削除アニメーション中にもう一度押された場合
    if (activeRemovalFinisher !== null) {
        // 現在の削除完了関数を一度退避
        const finishPreviousRemoval = activeRemovalFinisher;

        // 現在の削除を即座に完了
        finishPreviousRemoval();
    }
    // 更新後に最後の1セルしかなければ、次の削除はしない
    if (progression.length === 1) {
        return;
    }

    // 削除操作用の固定インデックス
    // コードインデックスと同じ
    const deleteIndex = selectedChordIndex;

    // 削除対象のセットchordSegmentを取得
    const chordSegment = chordTrack.querySelector(
        `.chord-segment[data-index="${deleteIndex}"]`
    )

    // 削除前の横幅を取得
    const segmentWidth = chordSegment.getBoundingClientRect().width;

    // 横幅を削除アニメーション用のCSS変数へ保存
    chordSegment.style.setProperty("--remove-start-width",`${segmentWidth}px`);

    if (progression.length > 1) {
        let nextCellIndex;
    if (deleteIndex < progression.length - 1){
        // 削除前のDOM上にある右隣の番号
        nextCellIndex = deleteIndex + 1;
        // 削除後、右隣はdeleteIndex番目になる
        selectedChordIndex = deleteIndex;
    }
    // 最後を削除する場合は左隣を選択
    else {
        nextCellIndex = deleteIndex - 1;
        selectedChordIndex = deleteIndex - 1;
    }

    // 削除する円
    const deletingCell = chordSegment.querySelector(".position-chord");

    // 次に選択する円
    const nextCell = chordTrack.querySelector(`.position-chord[data-index="${nextCellIndex}"]`);

    // 削除する円から選択状態を外す
    deletingCell.classList.remove("is-current");

    // 次の円はアニメーションなしで選択状態にする
    nextCell.style.transition = "none";
    nextCell.classList.add("is-current");

    // 次に選択したセルの内容を編集欄へ表示
    syncControlsWithSelectedChord();
}
        

    // 実行中のスクロールを止める
    stopTrackScrollAnimation();

    // 削除アニメーション終了時の処理
    function finishRemoval(event = null) {
        // animationendから呼ばれた場合だけ、
        // 終了したアニメーションの名前を確認する
        if (
            event !== null &&
            event.animationName !== "close-chord-segment"
        ) {
            return;
        }

        // 現在の削除処理は、ここで完了扱いにする
        activeRemovalFinisher = null;
        // 登録したイベントを外す
        chordSegment.removeEventListener("animationend",finishRemoval);

        // 配列から対象コードを1つ削除
        progression.splice(deleteIndex, 1);

        // 削除位置に次のセルが残っている場合
        if (deleteIndex < progression.length) {
            selectedChordIndex = deleteIndex;
        }
        // 最後のセルを削除した場合
        else{
            selectedChordIndex = progression.length - 1;
        }

        // 再描画直前のスクロール位置を保存
        const scrollLeftAfterRemoval = chordTrack.scrollLeft;

        // 削除後の配列から画面を作り直す
        renderProgression();

        // renderProgressionが開始した中央移動を中止
        stopTrackScrollAnimation();

        // 再描画前の視点へ戻す
        chordTrack.scrollLeft = scrollLeftAfterRemoval;
        loadRecommendations();
        console.log(
            "セルを削除しました:",
            progression
        );

        // CSSの削除アニメーションを開始
        chordSegment.classList.add("is-removing");

    }

    // 現在の削除を強制完了できるように、関数を保存
    activeRemovalFinisher = finishRemoval;

    // アニメーション終了を監視
    chordSegment.addEventListener(
        "animationend",
        finishRemoval
    );

    // CSSの削除アニメーションを開始
    chordSegment.classList.add("is-removing");
}

// ボタンに関数実行の機能を付ける
const deleteCellButton = document.getElementById("delete-cell-btn");
deleteCellButton.addEventListener("click",deleteSelectedCell);

// 入力欄以外でBackspaceを押したら、選択中セルを削除する
document.addEventListener("keydown", function(event) {
    if (event.key !== "Backspace") {
        return;
    }

    const target = event.target;
    const isFormField =
        target.tagName === "INPUT" ||
        target.tagName === "TEXTAREA" ||
        target.tagName === "SELECT" ||
        target.isContentEditable;

    if (isFormField) {
        return;
    }

    // ブラウザの「前のページへ戻る」動作を防ぐ
    event.preventDefault();
    deleteSelectedCell();
});

// 全てのコードの〇の情報取得
// .querySelectorAllは、引数の要素を持つCSSセレクター？まぁ、アイテムを全部取得して配列にする、というもの
// const position_chords = document.querySelectorAll(".position-chord");

// // 各〇にクリック処理を付けるよ
// // .forEach→配列内の各要素について～
// position_chords.forEach(function(btn){
//     btn.addEventListener("click",function(){
//         // すべての丸から選択状態を外す
//         position_chords.forEach(function(item) {
//             item.classList.remove("is-current");
//         });

//         // 選択位置にis-currentクラス追加する
//         btn.classList.add("is-current");

//         // 現在のインデックスを更新する
//         selectedChordIndex = Number(btn.dataset.index);
//         centerChord(btn);

//         console.log("選択中の位置：",selectedChordIndex);
//     });
// });
