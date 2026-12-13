/*
  Chordeley 試験用エクステンション（Studio One 6.6.4 で動くかの確認だけに使う）

  前提：曲のテンポは 120、拍子は 4/4
        → 1小節 = 2秒。3小節目は 4秒〜6秒
  トラック名が「Chordeley」のインストゥルメントトラックに書き込む

  部品の呼び方は studio-one-mcp（MIT ライセンス）を参考にした
  https://github.com/NeanderthalMan/studio-one-mcp
  https://github.com/S-kkipie/studio-one-mcp
*/

var TRACK_NAME = "Chordeley";
var PART_START_SECONDS = 4;   // 3小節目の頭
var PART_END_SECONDS = 6;     // 4小節目の頭

function hasFn(obj, key) { return !!obj && typeof obj[key] === "function"; }

// 結果を小窓で表示する（表示できない環境でも止まらないようにする）
function report(message) {
	try {
		if (Host.GUI && hasFn(Host.GUI, "alert")) { Host.GUI.alert(message); return; }
	} catch (e) {}
	try { if (hasFn(Host, "Console")) Host.Console.writeLine(message); } catch (e2) {}
}

function allTracks(context) {
	var out = [];
	var root = context.functions ? context.functions.root : null;
	if (!hasFn(root, "createIterator")) return out;
	var it = root.createIterator();
	while (it && hasFn(it, "done") && !it.done()) {
		var t = it.next();
		if (!t) break;
		out.push(t);
	}
	return out;
}

function findTrack(context) {
	var all = allTracks(context), hit = null, count = 0;
	for (var i = 0; i < all.length; i++) if (all[i].name === TRACK_NAME) { hit = all[i]; count++; }
	if (count === 0) return { error: "「" + TRACK_NAME + "」という名前のトラックがありません（トラック数 " + all.length + "）" };
	if (count > 1) return { error: "「" + TRACK_NAME + "」という名前のトラックが複数あります" };
	return { track: hit };
}

function mediaTime(context, seconds) {
	var f = context.functions;
	if (!hasFn(f, "newMediaTime")) return null;
	var t = f.newMediaTime();
	if (!t) return null;
	t.seconds = seconds;
	return t;
}

function secondsOf(time) { return time && typeof time.seconds === "number" ? time.seconds : null; }

function trackEvents(track) {
	var out = [];
	if (!hasFn(track, "createIterator")) return out;
	var it = track.createIterator(), ev;
	while (it && hasFn(it, "next") && (ev = it.next())) out.push(ev);
	return out;
}

// 3小節目（4秒の位置）にかかっているパートを探す
function findPartAt(track, seconds) {
	var list = trackEvents(track);
	for (var i = 0; i < list.length; i++) {
		var s = secondsOf(list[i].startTime), e = secondsOf(list[i].endTime);
		if (s !== null && e !== null && s <= seconds + 0.001 && seconds < e - 0.001) return list[i];
	}
	return null;
}

function musicFunctions(context) {
	var root = context.functions ? context.functions.root : null;
	var mf = hasFn(root, "createFunctions") ? root.createFunctions("MusicFunctions") : null;
	var need = ["createEvent", "insertEvent", "modifyPitch", "modifyVelocity", "resizeEvent", "moveEvent"];
	for (var i = 0; i < need.length; i++) if (!hasFn(mf, need[i])) return null;
	return mf;
}

// notes: [{ pitch, beat（パートの頭からの拍）, length（拍） }]
function insertNotes(mf, part, notes) {
	var added = 0;
	mf.executeImmediately = true;
	for (var i = 0; i < notes.length; i++) {
		var note = mf.createEvent("Note");
		if (!note) break;
		mf.insertEvent(part, note);
		mf.modifyPitch(note, notes[i].pitch);
		mf.modifyVelocity(note, 90 / 127);
		mf.resizeEvent(note, notes[i].length);
		mf.moveEvent(note, notes[i].beat);
		added++;
	}
	mf.executeImmediately = false;
	return added;
}

// ===== 試験1：パートを作って C を書く =====
function test1(context) {
	var found = findTrack(context);
	if (found.error) return found.error;

	var root = context.functions ? context.functions.root : null;
	var mp = hasFn(root, "createFunctions") ? root.createFunctions("MusicPartFunctions") : null;
	if (!hasFn(mp, "addMusicPart")) return "失敗：パートを作る機能（addMusicPart）が見つかりません";

	var mf = musicFunctions(context);
	if (!mf) return "失敗：ノートを書く機能（MusicFunctions）が見つかりません";

	var s = mediaTime(context, PART_START_SECONDS), e = mediaTime(context, PART_END_SECONDS);
	if (!s || !e) return "失敗：時間の指定（MediaTime）が作れません";

	mp.executeImmediately = true;
	var part = mp.addMusicPart(s, e, found.track);
	mp.executeImmediately = false;
	if (!part) return "失敗：パートが作られませんでした";

	// C3・E3・G3 を 4拍（1小節）ずつ
	var added = insertNotes(mf, part, [
		{ pitch: 48, beat: 0, length: 4 },
		{ pitch: 52, beat: 0, length: 4 },
		{ pitch: 55, beat: 0, length: 4 }
	]);
	return "試験1 成功：パートを作り、ノートを " + added + " 個書きました（期待値 3）";
}

// ===== 試験2：既存のパートに B を足す =====
function test2(context) {
	var found = findTrack(context);
	if (found.error) return found.error;

	var part = findPartAt(found.track, PART_START_SECONDS);
	if (!part) return "失敗：3小節目にパートがありません（先に試験1を実行してください）";

	var mf = musicFunctions(context);
	if (!mf) return "失敗：ノートを書く機能（MusicFunctions）が見つかりません";

	var added = insertNotes(mf, part, [{ pitch: 59, beat: 0, length: 4 }]);
	return "試験2 成功：ノートを " + added + " 個足しました（期待値 1）";
}

// ===== 試験3：選択中のパートから G を消す =====
function test3(context) {
	var fns = context.functions;
	if (!hasFn(fns, "deleteEvent")) return "失敗：ノートを消す機能（deleteEvent）が見つかりません";

	var notes = [];
	var it = context.iterator;
	while (it && hasFn(it, "done") && !it.done()) {
		var n = it.next();
		if (!n) break;
		notes.push(n);
	}
	if (notes.length === 0) return "失敗：ノートが渡されませんでした（パートを選択してから実行してください）";

	var removed = 0;
	for (var i = 0; i < notes.length; i++) {
		if (notes[i].pitch === 55) { fns.deleteEvent(notes[i]); removed++; }
	}
	return "試験3 成功：" + notes.length + " 個中、ソ（G3）を " + removed + " 個消しました（期待値 1）";
}

// Studio One から呼ばれる入口。エラーを外に投げると作業が止まるので、必ず受け止める
function makeTask(run) {
	return function () {
		this.interfaces = [Host.Interfaces.IEditTask];
		this.prepareEdit = function (context) { return Host.Results.kResultOk; };
		this.performEdit = function (context) {
			var message;
			try { message = run(context); }
			catch (err) { message = "エラー：" + (err && err.message ? err.message : String(err)); }
			report(message);
			return Host.Results.kResultOk;
		};
	};
}

var Test1Task = makeTask(test1);
var Test2Task = makeTask(test2);
var Test3Task = makeTask(test3);

function createTest1() { return new Test1Task(); }
function createTest2() { return new Test2Task(); }
function createTest3() { return new Test3Task(); }
