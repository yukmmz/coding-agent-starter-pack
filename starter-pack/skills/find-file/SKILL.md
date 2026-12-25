---
name: find-file
description: パソコンの中のファイルを探す。「〇〇のファイル、どこかにあるはず」「どこに保存したか忘れた」「先月ダウンロードした請求書を探して」「前に作った書類が見つからない」「この言葉が入っている文書を探して」と言われたときに使う。
---

# ファイル探し

**見るだけ。** 移動・削除・名前の変更・中身の変更はしない。

## 1. 手がかりをまとめる

場所・時期・種類（文書、表、写真など）・名前や中の言葉。
1 つでも手がかりがあれば、聞く前に探し始める。何も無いときだけ、覚えていることを聞く。

## 2. 狭い範囲から探す

見つかったら、次へ広げない。

1. 言われた場所
2. 親フォルダ、デスクトップ、ダウンロード、書類
3. クラウドのフォルダ（OneDrive、iCloud Drive、Google ドライブ、Dropbox）
4. ホームフォルダ全体。時間がかかることを伝えてから行う。

システムのフォルダ、隠しフォルダ、Mac の `~/Library`（iCloud Drive とクラウドの場所を除く）、Windows の `AppData` は見ない。

名前は一部だけで探し、ひらがな・漢字・英語の言い換えも試す（例: 請求書、せいきゅう、invoice）。
ダウンロードしたファイルは名前が英数字だけのことが多い。名前で見つからなければ、時期と種類で絞り、中の言葉で確かめる。

### Mac

```bash
# 名前と中の言葉（PDF や Word の中も探せる）
mdfind -onlyin ~/Downloads "請求書"
# 時期と種類（最近 60 日の PDF）
find ~/Downloads -maxdepth 3 -iname "*.pdf" -mtime -60
```

`mdfind` で何も出なくても、無いとは限らない。`find` でも確かめる。

### Windows（PowerShell）

```powershell
# 場所を調べる（OneDrive の中のことがある）
[Environment]::GetFolderPath('Desktop')
[Environment]::GetFolderPath('MyDocuments')
$s = New-Object -ComObject Shell.Application
$dl = $s.NameSpace('shell:Downloads').Self.Path

# 名前・時期・種類
Get-ChildItem $dl -Recurse -File -ErrorAction Ignore |
  Where-Object { $_.Name -like '*請求*' -and
    $_.LastWriteTime -gt (Get-Date).AddDays(-60) } |
  Select-Object FullName, LastWriteTime, Length
```

中の言葉で探すときは、Windows の検索の仕組みを使う（PDF や Word の中も探せる）。

```powershell
$c = New-Object -ComObject ADODB.Connection
$c.Open("Provider=Search.CollatorDSO;" +
  "Extended Properties='Application=Windows';")
$q = "SELECT System.ItemPathDisplay FROM SystemIndex " +
  "WHERE SCOPE='file:$dl' AND CONTAINS('""請求書""')"
$r = $c.Execute($q)
while (-not $r.EOF) {
  $r.Fields.Item(0).Value; $r.MoveNext() }
```

## 3. 候補を確かめる

中身を読める候補は、少しだけ読んで合っているかを見る。関係のない個人的な内容を、返事に書かない。
クラウドにだけあるファイルは、開くとダウンロードが始まる。大きいものは開く前に伝える。

## 4. 伝える

- いちばん合いそうなものを先に、多くて 5 件。名前、場所（「ダウンロードの中」のような言葉）、日付、そう思った理由を書く。
- 「開きますか？」と聞く。開くときは、Mac は `open`、Windows は `Invoke-Item` を使う。
- 見つからないときは、探した場所を伝え、次に広げる場所か、思い出してほしいことを 1 つ聞く。ごみ箱に入っている場合があることも伝える。
