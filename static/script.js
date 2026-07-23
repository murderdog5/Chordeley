let selectedRoot = null;
let selectedQuality = "maj";
let selectedTensions = []; 

let progression = [];
// // ルート選択ボタン取得→リスト化
const chord_btns = document.querySelectorAll(".chord-btn");
// // 選択時に
// // 1. .selectedクラスを追加して見た目を変更
// // 2. 変数selectedRootに選択したボタンの文字を代入
chord_btns.forEach(function(btn){
    btn.addEventListener("click",function(){
        chord_btns.forEach(function(i){i.classList.remove("selected")});
        btn.classList.add("selected");
        selectedRoot = btn.textContent;
        console.log(btn.textContent);
    });
});

const quality_btns = document.querySelectorAll(".quality-btn");
quality_btns.forEach(function(btn){
    btn.addEventListener("click",function(){
        quality_btns.forEach(function(i){i.classList.remove("selected")});
        btn.classList.add("selected");
        selectedQuality = btn.textContent;
        console.log(btn.textContent);
    });
});

const tension_btns = document.querySelectorAll(".tension-btn");
tension_btns.forEach(function(btn){
    btn.addEventListener("click",function(){
        if(btn.classList.contains("selected")){
            btn.classList.remove("selected");
            selectedTensions = selectedTensions.filter(item => item!==btn.textContent);
        }
        else{
            btn.classList.add("selected");
            selectedTensions.push(btn.textContent);
            console.log(btn.textContent);
        }
    });
});


//コード進行の追加
//多分選択型にするので消える？

const add_btn = document.querySelector(".add-btn");     
/*↑↑↑　querySelectorはclassを取得するもの、では厳密にはなくて。。。　
CSSと同じで.(なんちゃら)でクラス、#（なんちゃら）でid、（なんちゃら,buttonとか）でタグ取得できる*/
add_btn.addEventListener("click",function(){            
/* ↑↑↑ .addEventListener自体は、HTMLから取得した要素に元からついているメソッド。
要素.addEventListener(イベント名, 実行する関数, オプション);で3つの引数をとる。
[イベント名]されたとき、[実行する関数]を実行する。[オプション]で1回まで、みたいな設定ができる。*/
    if(!selectedRoot){  //上の方で定義された、ボタンが押されたときに格納されるルート
        return
    }
    else{
        if(selectedTensions.length === 0){
            progression.push(selectedRoot+selectedQuality)
        }
        else{
            progression.push(`${selectedRoot}${selectedQuality}(${selectedTensions.join(",")})`)
        }

    }
        
    let prog_str = progression.join(" → ");
    document.getElementById("progression-display").textContent = prog_str;
});

const save_btn = document.getElementById("save-btn");
save_btn.addEventListener("click",function(){
    fetch("http://localhost:8000/save", {
    method: "POST",                           // 「送る」操作
    headers: {"Content-Type": "application/json"}, // 「JSON形式で送ります」
    body: JSON.stringify({
    title: document.getElementById("title-input").value,
    chords: document.getElementById("progression-display").textContent,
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
    .then(function () {
        progression = [];

        document.getElementById("progression-display").textContent = "";
        document.getElementById("title-input").value = "";
        document.getElementById("key-input").value = "";
        document.getElementById("memo-input").value = "";
        document.getElementById("tags-input").value = "";

        loadProgressions();

        document.getElementById("edit-page").style.display = "none";
        document.getElementById("home").style.display = "flex";
    })
    .catch(function (error) {
        console.error(error);
        alert("コード進行を保存できませんでした");
    });
});

function loadProgressions(){
    document.getElementById("saved-list").innerHTML = "";
    fetch("http://localhost:8000/progressions")
        .then(function(response) {
            return response.json();  // JSON文字列 → JS オブジェクトに変換
        })
        .then(function(data) {
            data.forEach(function(item){
                document.getElementById("saved-list").innerHTML += 
                `<tr>
                    <td class="table-data">${item.title}</td>
                    <td class="table-data">${item.chords}</td>
                    <td class="table-data">${item.key_root}</td>
                    <td class="table-data">${item.created_at}</td>
                    <td class="table-data"><button class="delete-btn" data-id="${item.id}">🗑️</button></td>
                </tr>`
            });
                document.querySelectorAll(".delete-btn").forEach(function(btn){
                btn.addEventListener("click",function(){
                    const id = btn.dataset.id;
                    fetch(`http://localhost:8000/progressions/${id}`, {
                        method: "DELETE"
                    }).then(function() {
                        loadProgressions();  // 一覧を再読み込み
                    });
                });
            });
        });
}

document.getElementById("back-btn").addEventListener("click", function () {
    document.getElementById("edit-page").style.display = "none";
    document.getElementById("home").style.display = "flex";
});

loadProgressions();
//進行追加ボタンが押されたとき、ページを遷移する
document.getElementById("add").addEventListener("click",function(){
    document.getElementById("home").style.display = "none";
    document.getElementById("edit-page").style.display = "block";
});


