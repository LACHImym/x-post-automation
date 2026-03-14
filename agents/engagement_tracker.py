"""
エージェント⑥: エンゲージメント取得
投稿済みのポストのエンゲージメント（インプレッション・いいね・リポスト・保存）を
X API v2から取得し、NotionのDBX投稿に書き戻します。

【フロー】
1. Notionから「投稿済み」かつ投稿URLがあるページを取得
2. ツイートIDを抽出
3. X API v2 で public_metrics を取得
4. Notionの各ページを更新
"""
import re
import time
from datetime import datetime, timedelta
from notion_client import Client
import tweepy
from config import (
    NOTION_API_KEY, NOTION_POSTS_DB_ID,
    X_BEARER_TOKEN, ENGAGEMENT_LOOKBACK_DAYS
)


def update_engagement():
    """投稿済みツイートのエンゲージメントを一括取得し、Notionに書き戻す"""
    print("📈 [Agent 6] エンゲージメント取得を開始...")

    notion = Client(auth=NOTION_API_KEY)
    x_client = tweepy.Client(bearer_token=X_BEARER_TOKEN)

    # ── STEP 1: Notionから対象ページを取得 ──
    pages = _fetch_posted_pages(notion)
    if not pages:
        print("  ℹ️ エンゲージメント更新対象の投稿がありません")
        return {"updated": 0, "errors": 0}

    print(f"  📋 {len(pages)}件の投稿を処理します")

    # ── STEP 2: ツイートIDを抽出 ──
    tweet_page_map = {}  # tweet_id -> page info
    for page in pages:
        tweet_id = _extract_tweet_id(page)
        if tweet_id:
            tweet_page_map[tweet_id] = page

    if not tweet_page_map:
        print("  ⚠️ 有効なツイートIDが見つかりませんでした")
        return {"updated": 0, "errors": 0}

    print(f"  🔗 {len(tweet_page_map)}件のツイートIDを抽出")

    # ── STEP 3: X API v2 でメトリクスを一括取得（100件ずつバッチ処理）──
    all_tweet_ids = list(tweet_page_map.keys())
    metrics_map = {}  # tweet_id -> metrics

    for batch_start in range(0, len(all_tweet_ids), 100):
        batch_ids = all_tweet_ids[batch_start:batch_start + 100]

        try:
            response = x_client.get_tweets(
                ids=batch_ids,
                tweet_fields=["public_metrics", "organic_metrics", "created_at"],
                user_auth=False
            )

            if response.data:
                for tweet in response.data:
                    pm = tweet.public_metrics or {}
                    metrics_map[str(tweet.id)] = {
                        "impressions": pm.get("impression_count", 0),
                        "likes": pm.get("like_count", 0),
                        "retweets": pm.get("retweet_count", 0),
                        "bookmarks": pm.get("bookmark_count", 0),
                        "replies": pm.get("reply_count", 0),
                        "quotes": pm.get("quote_count", 0),
                    }

            if response.errors:
                for err in response.errors:
                    tid = err.get("resource_id", "?")
                    print(f"    ⚠️ ツイート {tid}: {err.get('detail', 'エラー')}")

        except tweepy.TooManyRequests:
            print("  ⏳ レート制限に達しました。15分待機します...")
            time.sleep(15 * 60 + 10)
            # リトライ
            try:
                response = x_client.get_tweets(
                    ids=batch_ids,
                    tweet_fields=["public_metrics"],
                    user_auth=False
                )
                if response.data:
                    for tweet in response.data:
                        pm = tweet.public_metrics or {}
                        metrics_map[str(tweet.id)] = {
                            "impressions": pm.get("impression_count", 0),
                            "likes": pm.get("like_count", 0),
                            "retweets": pm.get("retweet_count", 0),
                            "bookmarks": pm.get("bookmark_count", 0),
                            "replies": pm.get("reply_count", 0),
                            "quotes": pm.get("quote_count", 0),
                        }
            except Exception as e:
                print(f"  ❌ リトライ失敗: {e}")

        except Exception as e:
            print(f"  ❌ X API取得エラー: {e}")

        # バッチ間の待機（レート制限対策）
        if batch_start + 100 < len(all_tweet_ids):
            time.sleep(1)

    print(f"  📊 {len(metrics_map)}件のメトリクスを取得")

    # ── STEP 4: Notionに書き戻し ──
    updated = 0
    errors = 0

    for tweet_id, metrics in metrics_map.items():
        page_info = tweet_page_map.get(tweet_id)
        if not page_info:
            continue

        page_id = page_info["id"]
        try:
            update_props = {
                "インプレッション": {"number": metrics["impressions"]},
                "いいね": {"number": metrics["likes"]},
                "リポスト": {"number": metrics["retweets"]},
                "保存": {"number": metrics["bookmarks"]},
            }

            notion.pages.update(
                page_id=page_id,
                properties=update_props
            )
            updated += 1

            # ページタイトルを取得（ログ用）
            title_prop = page_info.get("properties", {}).get("名前", {}).get("title", [])
            title = title_prop[0].get("plain_text", "")[:30] if title_prop else page_id[:8]
            print(f"    ✅ {title}... → imp:{metrics['impressions']:,} / ♥{metrics['likes']:,} / RT:{metrics['retweets']:,} / 📑{metrics['bookmarks']:,}")

        except Exception as e:
            errors += 1
            print(f"    ❌ Notion更新エラー ({page_id[:8]}): {e}")

        # Notion API制限対策
        time.sleep(0.35)

    print(f"\n✅ [Agent 6] エンゲージメント更新完了: {updated}件更新 / {errors}件エラー")
    return {"updated": updated, "errors": errors}


def _fetch_posted_pages(notion: Client) -> list:
    """
    Notionから投稿済みかつURLがあるページを取得。
    ENGAGEMENT_LOOKBACK_DAYS日以内の投稿を対象とする。
    """
    cutoff = (datetime.now() - timedelta(days=ENGAGEMENT_LOOKBACK_DAYS)).strftime("%Y-%m-%d")

    all_pages = []
    has_more = True
    start_cursor = None

    while has_more:
        query_params = {
            "database_id": NOTION_POSTS_DB_ID,
            "filter": {
                "and": [
                    {"property": "ステータス", "status": {"equals": "投稿済み"}},
                    {"property": "投稿URL", "url": {"is_not_empty": True}},
                    {"property": "日付", "date": {"on_or_after": cutoff}},
                ]
            },
            "page_size": 100,
        }
        if start_cursor:
            query_params["start_cursor"] = start_cursor

        try:
            response = notion.databases.query(**query_params)
            all_pages.extend(response.get("results", []))
            has_more = response.get("has_more", False)
            start_cursor = response.get("next_cursor")
        except Exception as e:
            print(f"  ❌ Notion検索エラー: {e}")
            break

    return all_pages


def _extract_tweet_id(page: dict) -> str:
    """投稿URLからツイートIDを抽出"""
    url_prop = page.get("properties", {}).get("投稿URL", {}).get("url", "")
    if not url_prop:
        return ""

    # https://x.com/user/status/1234567890 or https://twitter.com/user/status/1234567890
    match = re.search(r"/status/(\d+)", url_prop)
    return match.group(1) if match else ""


# ── 過去のインポート済みツイートにもエンゲージメントを埋めるユーティリティ ──

def backfill_engagement(batch_size: int = 100, max_batches: int = 30):
    """
    過去のインポート済み投稿（インプレッション=0 or None）に対して
    エンゲージメントデータを遡及的に取得する。
    X API Basicプランの制限: 10,000ツイート/月, 15分あたり300リクエスト
    """
    print("📈 [Backfill] 過去投稿のエンゲージメント遡及取得を開始...")

    notion = Client(auth=NOTION_API_KEY)
    x_client = tweepy.Client(bearer_token=X_BEARER_TOKEN)

    # インプレッションが未設定の投稿済みページを取得
    all_pages = []
    has_more = True
    start_cursor = None

    while has_more:
        query_params = {
            "database_id": NOTION_POSTS_DB_ID,
            "filter": {
                "and": [
                    {"property": "ステータス", "status": {"equals": "投稿済み"}},
                    {"property": "投稿URL", "url": {"is_not_empty": True}},
                    {
                        "or": [
                            {"property": "インプレッション", "number": {"equals": 0}},
                            {"property": "インプレッション", "number": {"is_empty": True}},
                        ]
                    },
                ]
            },
            "page_size": 100,
        }
        if start_cursor:
            query_params["start_cursor"] = start_cursor

        try:
            response = notion.databases.query(**query_params)
            all_pages.extend(response.get("results", []))
            has_more = response.get("has_more", False)
            start_cursor = response.get("next_cursor")
        except Exception as e:
            print(f"  ❌ Notion検索エラー: {e}")
            break

    print(f"  📋 {len(all_pages)}件の未取得投稿を検出")

    # バッチ処理
    total_updated = 0
    total_errors = 0
    batch_count = 0

    for i in range(0, len(all_pages), batch_size):
        if batch_count >= max_batches:
            print(f"  ⏸️ 最大バッチ数 ({max_batches}) に達しました。残りは次回実行で処理します。")
            break

        batch_pages = all_pages[i:i + batch_size]
        tweet_page_map = {}

        for page in batch_pages:
            tweet_id = _extract_tweet_id(page)
            if tweet_id:
                tweet_page_map[tweet_id] = page

        if not tweet_page_map:
            continue

        batch_ids = list(tweet_page_map.keys())

        try:
            response = x_client.get_tweets(
                ids=batch_ids,
                tweet_fields=["public_metrics"],
                user_auth=False
            )

            if response.data:
                for tweet in response.data:
                    pm = tweet.public_metrics or {}
                    page_info = tweet_page_map.get(str(tweet.id))
                    if not page_info:
                        continue

                    try:
                        notion.pages.update(
                            page_id=page_info["id"],
                            properties={
                                "インプレッション": {"number": pm.get("impression_count", 0)},
                                "いいね": {"number": pm.get("like_count", 0)},
                                "リポスト": {"number": pm.get("retweet_count", 0)},
                                "保存": {"number": pm.get("bookmark_count", 0)},
                            }
                        )
                        total_updated += 1
                        time.sleep(0.35)
                    except Exception as e:
                        total_errors += 1
                        print(f"    ❌ 更新エラー: {e}")

            if response.errors:
                for err in response.errors:
                    total_errors += 1

        except tweepy.TooManyRequests:
            print("  ⏳ レート制限。15分待機...")
            time.sleep(15 * 60 + 10)
        except Exception as e:
            print(f"  ❌ API取得エラー: {e}")

        batch_count += 1
        print(f"  📦 バッチ {batch_count}: {len(batch_ids)}件処理 (累計更新: {total_updated}件)")

        # バッチ間待機
        time.sleep(2)

    remaining = len(all_pages) - (batch_count * batch_size)
    if remaining > 0:
        print(f"  📌 残り約 {max(remaining, 0)} 件は次回実行で処理されます")

    print(f"\n✅ [Backfill] 完了: {total_updated}件更新 / {total_errors}件エラー")
    return {"updated": total_updated, "errors": total_errors, "remaining": max(remaining, 0)}
