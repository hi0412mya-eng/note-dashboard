# note RSSダッシュボード (GitHub Pages版)

GitHub Actions を使って1時間ごとに note のRSSを取得し、GitHub Pages で公開する完全静的ダッシュボードです。

## セットアップ手順
1. GitHub で新しいリポジトリ（Public または Pages対応リポジトリ）を作成します。
2. このフォルダの中身（`.github/workflows/update-feeds.yml`, `creators.json`, `fetch_feeds.py`, `index.html`）をすべてアップロード（プッシュ）します。
3. リポジトリの **Actions** タブを開き、「Update note RSS feeds」を選んで **Run workflow** を1回実行します（`feeds.json` が自動生成されます）。
4. リポジトリの **Settings** → **Pages** → Source を **Deploy from a branch**（`main` / `root`）に設定して保存します。
5. 数分後に表示される `https://<ユーザー名>.github.io/<リポジトリ名>/` をブラウザで開けば完了です。

## 作者の追加方法
GitHub上で `creators.json` を開き、以下の形式で作者を追加してコミットすると、自動で `feeds.json` が更新されます。

```json
{
  "id": "ユーザーID",
  "name": "表示名",
  "rssUrl": "https://note.com/ユーザーID/rss"
}
```
