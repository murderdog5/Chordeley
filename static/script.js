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
let selectedQuality = "maj";
let selectedTensions = []; 

// 進行記録リスト（現在ダミーデータ配置）
let progression = [
    { root: "C", quality: "maj", tensions: [] },
    { root: "F", quality: "maj", tensions: [] },
    { root: "G", quality: "7", tensions: [] },
    { root: "C", quality: "maj", tensions: [] },
    { root: "A", quality: "min", tensions: [] }
];
// ===== コード編集欄の取得 =====
const root_select = document.getElementById("root-select");
const quality_select = document.getElementById("quality-select");
const tension_checkboxes = document.querySelectorAll(".tension-checkbox");
const tension_summary = document.getElementById("tension-summary");

// どの入力項目が変わっても、選択中セルを即座に更新する
root_select.addEventListener("change", updateSelectedChordFromControls);
quality_select.addEventListener("change", updateSelectedChordFromControls);

tension_checkboxes.forEach(function(checkbox) {
    checkbox.addEventListener("change", updateSelectedChordFromControls);
});


// モデルに入れるためのメジャー表記と半音記号の変換
function toModelChord(root, quality){
    let modelRoot = root.replace("#","s");

    if (quality === "maj") {
        return modelRoot;
    }

    return modelRoot+quality;
}

// モデルのコード文字列を、現在の編集データ形式へ変換する
function fromModelChord(modelChord) {
    if (!/^[A-G]/.test(modelChord)) {
        return null;
    }

    const qualityBySuffix = {
        "": "maj",
        "maj": "maj",
        "min": "min",
        "7": "7",
        "maj7": "maj7",
        "min7": "min7",
        "dim": "dim",
        "aug": "aug",
        "sus4": "sus4"
    };

    function hasSupportedSuffix(suffix) {
        return Object.prototype.hasOwnProperty.call(
            qualityBySuffix,
            suffix
        );
    }

    let root = modelChord[0];
    let suffix = modelChord.slice(1);

    // まずナチュラル音として解釈する。
    // 解釈できなければ、2文字目のs・bを臨時記号として扱う。
    if (!hasSupportedSuffix(suffix)) {
        const accidental = modelChord[1];
        const accidentalSuffix = modelChord.slice(2);

        if (
            (accidental === "s" || accidental === "b") &&
            hasSupportedSuffix(accidentalSuffix)
        ) {
            root += accidental === "s" ? "#" : "b";
            suffix = accidentalSuffix;
        }
        else {
            return null;
        }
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

    return {
        root: root,
        quality: qualityBySuffix[suffix],
        tensions: []
    };
}


// ===== コードをjson形式から表示用文字列へ変換 =====
function formatChord(chord){
    let chordText = chord.root;
    let displayQuality = chord.quality;

    if (displayQuality === "min") {
        displayQuality = "m";
    }

    // メジャーコードを「Cmaj」ではなく、「C」と表示
    if (chord.quality !== "maj"){
        chordText += displayQuality;
    };
    

    if (chord.tensions.length > 0) {
        chordText +=`(${chord.tensions.join(",")})`;
    }

    return chordText;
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

    const mainText = document.createElement("span");
    mainText.classList.add("chord-main-text");
    mainText.textContent = formatChord({
        root: chord.root,
        quality: chord.quality,
        tensions: []
    });
    button.appendChild(mainText);

    if (chord.tensions.length > 0) {
        const tensionText = document.createElement("span");
        tensionText.classList.add("chord-tension-text");
        tensionText.textContent = `(${chord.tensions.join(",")})`;
        button.appendChild(tensionText);
    }
}

// 文字調性
function fitChordText(button) {
    let fontSize = 26;

    button.style.fontSize = `${fontSize}px`;

    // 文字が円からはみ出している間、1pxずつ縮小
    while (
        (
            button.scrollWidth > button.clientWidth ||
            button.scrollHeight > button.clientHeight
        ) &&
        fontSize > 11
    ) {
        fontSize -= 1;
        button.style.fontSize = `${fontSize}px`;
    }
}

// テンション欄の見出しを、現在の選択内容に合わせる
function updateTensionSummary() {
    if (selectedTensions.length === 0) {
        tension_summary.textContent = "テンション：なし";
        return;
    }

    tension_summary.textContent =
        `テンション：${selectedTensions.join(", ")}`;
}

// 編集欄の内容を、選択中セルとprogressionへ即座に反映する
function updateSelectedChordFromControls() {
    selectedRoot = root_select.value;
    selectedQuality = quality_select.value;
    selectedTensions = [];

    tension_checkboxes.forEach(function(checkbox) {
        if (checkbox.checked) {
            selectedTensions.push(checkbox.value);
        }
    });

    const editedChord = {
        root: selectedRoot,
        quality: selectedQuality,
        tensions: [...selectedTensions]
    };

    progression[selectedChordIndex] = editedChord;

    const selectedButton = document.querySelector(
        `.position-chord[data-index="${selectedChordIndex}"]`
    );

    setChordCellContent(selectedButton, editedChord);
    fitChordText(selectedButton);
    updateTensionSummary();

    console.log("更新後のコード進行:", progression);
}

// 選択したセルのデータを、プルダウンとチェックボックスへ反映する
function syncControlsWithSelectedChord() {
    const selectedChord = progression[selectedChordIndex];

    selectedRoot = selectedChord.root;
    selectedQuality = selectedChord.quality;
    selectedTensions = [...selectedChord.tensions];

    root_select.value = selectedRoot;
    quality_select.value = selectedQuality;

    tension_checkboxes.forEach(function(checkbox) {
        checkbox.checked = selectedTensions.includes(checkbox.value);
    });

    updateTensionSummary();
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
    const appliedChord = {
        root: recommendedChord.root,
        quality: recommendedChord.quality,
        tensions: [...recommendedChord.tensions]
    };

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
function loadRecommendations() {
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

    // 現在位置より左側にある、完成済みコードだけをモデル入力にする
    const modelContext = progression
        .slice(0, selectedChordIndex)
        .filter(function(chord) {
            return chord.root !== "" && chord.quality !== "";
        })
        .map(function(chord) {
            return toModelChord(chord.root, chord.quality);
        });

    fetch("http://localhost:8000/recommend", {
        method: "POST",
        headers: {
            "Content-Type": "application/json"
        },
        body: JSON.stringify({
            chords: modelContext,
            top_k: 3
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

        data.recommendations.slice(0, 3).forEach(function(item) {
            const recommendationCell = document.createElement("button");
            const percentage = (item.probability * 100).toFixed(1);
            const parsedChord = fromModelChord(item.chord);

            recommendationCell.type = "button";
            recommendationCell.classList.add("floating-recommendation-cell");

            if (parsedChord === null) {
                recommendationCell.textContent = item.chord;
                recommendationCell.title =
                    `${percentage}%・現在の編集形式では適用できません`;
                recommendationCell.disabled = true;
            }
            else {
                recommendationCell.textContent = formatChord(parsedChord);
                recommendationCell.title = `${percentage}%・クリックして適用`;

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

// タイトル欄でEnterを押したら、改行せずに編集を終える
titleInput.addEventListener("keydown", function(event) {
    if (event.key === "Enter") {
        event.preventDefault();
        titleInput.blur();
    }
});

save_btn.addEventListener("click",function(){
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
            chords: progression,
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
        alert(
            isUpdating
                ? "コード進行を上書き保存しました"
                : "コード進行を保存しました"
        );
    })
    .catch(function (error) {
        console.error(error);
        alert("コード進行を保存できませんでした");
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
    progression = item.chords.map(function(chord) {
        return {
            root: chord.root,
            quality: chord.quality,
            tensions: [...chord.tensions]
        };
    });

    if (progression.length === 0) {
        progression.push({
            root: "",
            quality: "",
            tensions: []
        });
    }

    selectedChordIndex = 0;

    titleInput.textContent = item.title;
    document.getElementById("key-input").value = item.key_root || "";
    document.getElementById("memo-input").value = item.memo || "";
    document.getElementById("tags-input").value = item.tags || "";

    save_btn.textContent = "変更を保存";
    renderProgression();

    document.getElementById("home").style.display = "none";
    document.getElementById("edit-page").style.display = "block";
    loadRecommendations();
}

// 新規作成用の空の編集画面を準備する
function openNewProgressionEditor() {
    editingProgressionId = null;
    progression = [{
        root: "",
        quality: "",
        tensions: []
    }];
    selectedChordIndex = 0;

    titleInput.textContent = "";
    document.getElementById("key-input").value = "";
    document.getElementById("memo-input").value = "";
    document.getElementById("tags-input").value = "";

    save_btn.textContent = "コード進行を保存";
    renderProgression();

    document.getElementById("home").style.display = "none";
    document.getElementById("edit-page").style.display = "block";
    loadRecommendations();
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
    const newChord = {
        root: "",
        quality: "",
        tensions: []
    };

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

    // CSSの--chord-sizeを取得
    const trackStyle = getComputedStyle(chordTrack); // chordTrack内にある→chordTrackはコード編集関連関数の最初の方で作っている
    const chordSizeText = trackStyle.getPropertyValue("--chord-size");

    // "100px"から数値の100だけを取り出す
    const chordSize = parseFloat(chordSizeText);

    // 外箱が完全に広がったあとのセル中心を予測
    const predictedCellCenter = slotRect.left + chordSize / 2;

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
}

// コードが1つもなければ、空白セルを1つ追加する
// 初期インデックス番号を0にする
if (progression.length === 0) {
    progression.push({
        root: "",
        quality: "",
        tensions: []
    });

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
