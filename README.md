# JMA Weather Card

気象庁の公開予報から、日本語の朝の天気カードをSVG画像として生成します。実行入口は `weather_card.py` です。AI、APIキー、PowerShellは不要です。朝ニュースとごみ収集は含みません。市場データの自動取得は行いません。

## 使い方

Python 3.10以降。インターネット接続と、日本語を表示できるブラウザが必要です。

```sh
python -m pip install Pillow astronomy-engine
python weather_card.py --demo --output demo.svg
python weather_card.py --municipality 13101 --output weather.svg
```

`--demo` は見本データで動き、ネット接続も外部ライブラリも不要です。生成したSVGをブラウザで開いてください。実データは日本時間5時の公開後に取得してください。過去の日付を検索するアーカイブ機能はありません。

## 市区町村設定

地域設定はPythonコードとは別です。リポジトリに入っているのは `locations.example.json` の千代田区（13101）だけです。自分の地域を追加するときは、例をリポジトリ外のファイルにコピーして編集し、`--config` で指定してください。設定が1地点なら `--municipality` は省略できます。同じフォルダで試す場合は `locations.local.json` とするとGitの追跡対象外になります。

- `grid`: 気象庁の代表格子点の経度・緯度
- `forecast_office` と `precipitation_area`: 府県予報区と、降水確率の予報区域コード。千代田区は東京都（130000）、降水確率は東京地方（130010）
- `solar`: 日の出・日の入りの基準点の緯度・経度・標高（m）

気象庁の市区町村等のコード（自治体5桁＋`00`）から予報区域をたどれます。予報区域と5km格子は別です。未設定の市区町村を別の地域で代用することはありません。

背景は気象庁の3時間ごとの天気を6時間にまとめたものです。天気が取れないときだけ、降水確率30%以上を雨の背景にします（氷点下の補助判定あり）。背景の雨粒は雨量を示しません。気温は当日6時から翌日6時まで。最初の6時が欠けた場合は前日17時発表の同じ時刻の予報を探し、それもなければ空欄です。

## 株価・為替（任意）

自分で用意したJSONを `--market-json quotes.json` で渡すと、USD・NIK・SPXの現在値と変化幅も表示できます。キーは必要なものだけで構いません。下は架空の数値です。

```json
{"usdjpy":{"value":150.20,"delta":0.35},"nikkei":{"value":40000,"delta":120},"sp500":{"value":6000,"delta":-5}}
```

## ファイル構成

- `weather_card.py`: コマンドラインの入口
- `card_config.py`: 地域設定と任意の市場データの読み込み・検証
- `jma_forecast.py`: 気象庁のデータ取得と日の出・日の入り・月の計算
- `svg_card.py`: カードの描画とデモ用データ
- `locations.example.json`: 千代田区の公開サンプル

## データ出典

- [気象庁・天気分布予報](https://www.jma.go.jp/jma/kishou/know/kurashi/bunpu.html)
- [気象庁・府県天気予報](https://www.jma.go.jp/bosai/forecast/)
- [気象庁・予報区域コード](https://www.jma.go.jp/bosai/common/const/area.json)

公開ウェブページ用のデータを参照するため、配信仕様の変更や欠測により取得できない場合があります。


## テスト

通信なしで実行できます。ルートフォルダで `python -m unittest discover -s tests -v` を実行してください。
