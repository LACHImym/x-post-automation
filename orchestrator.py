"""
マルチエージェント X投稿自動化 - オーケストレーター
========================================================
全6つのエージェントを順番に呼び出し、毎日3件の投稿素材を生成してNotionに保存します。

フロー:
  [Agent 1] スタイル参照        → style_guide（DBX投稿から高評価投稿を分析）
  [Agent 2a] ニュースリサーチ   → news_items（1件）→ DBclaudeに保存
  [Agent 2b] 作品解説リサーチ   → artwork_items（2件）→ DB作品リストから取得
  For 各ネタ (3回):
    [Agent 3] コンテンツ生成     → content（few-shot付き）
    [Agent 4] 画像参考提案       → image_suggestion（実在作品推奨）
    [Agent 5] Notion保存        → DBX投稿に保存 + リレーション接続
  [Agent 6] エンゲージメント取得 → X APIから指標を取得 → Notionに書き戻し
"""
import sys
import time
from datetime import datetime

# Config & Agents
from config import validate_config, NEWS_POSTS, ARTWORK_POSTS, POSTS_PER_RUN, X_BEARER_TOKEN
from agents.account_analyzer import analyze_account
from agents.news_researcher import research_news, research_artwork
from agents.content_generator import generate_content
from agents.image_prompt_creator import create_image_prompt
from agents.notion_writer import save_to_notion
from agents.engagement_tracker import update_engagement


def run():
    """メイン実行関数"""
    start_time = time.time()
    print("=" * 60)
    print(f"🚀 X投稿自動化システム 開始: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    print(f"   配分: ニュース{NEWS_POSTS}件 + 作品解説{ARTWORK_POSTS}件 = 計{POSTS_PER_RUN}件")
    print("=" * 60)

    # ── 設定確認 ─────────────────────────────────────────
    if not validate_config():
        sys.exit(1)

    results = []

    # ── STEP 1: スタイル参照（PDCAサイクル）───────────────
    print("\n📊 STEP 1: スタイル参照（過去の高評価投稿を分析）")
    print("-" * 40)
    style_guide = analyze_account()

    # ── STEP 2a: ニュースリサーチ ──────────────────────────
    print(f"\n📰 STEP 2a: ニュースリサーチ（{NEWS_POSTS}件）")
    print("-" * 40)
    news_items = []
    if NEWS_POSTS > 0:
        news_result = research_news(style_guide)
        if isinstance(news_result, list):
            news_items = news_result[:NEWS_POSTS]
        elif isinstance(news_result, dict):
            news_items = news_result.get("selected_news", [])[:NEWS_POSTS]

    if NEWS_POSTS > 0 and len(news_items) < NEWS_POSTS:
        print(f"  ⚠️ ニュースが{len(news_items)}件しか取得できませんでした（目標: {NEWS_POSTS}件）")

    # ── STEP 2b: 作品解説リサーチ ──────────────────────────
    print(f"\n🎨 STEP 2b: 作品解説リサーチ（{ARTWORK_POSTS}件）")
    print("-" * 40)
    artwork_items = []
    if ARTWORK_POSTS > 0:
        artwork_items = research_artwork(style_guide)
        if len(artwork_items) < ARTWORK_POSTS:
            print(f"  ⚠️ 作品解説が{len(artwork_items)}件しか取得できませんでした（目標: {ARTWORK_POSTS}件）")

    # ── 全ネタを統合 ──────────────────────────────────────
    all_items = news_items + artwork_items
    total = len(all_items)

    if total == 0:
        print("\n❌ 投稿ネタが0件です。処理を終了します。")
        return []

    print(f"\n📋 合計{total}件のネタを処理します（ニュース{len(news_items)}件 + 作品{len(artwork_items)}件）")

    # ── STEP 3-5: 各ネタに対して投稿生成 ──────────────────
    for i, item in enumerate(all_items):
        post_num = i + 1
        source_type = item.get("source_type", "news")
        type_label = "🎨 作品解説" if source_type == "artwork" else "📰 ニュース"

        print(f"\n{'=' * 60}")
        print(f"📌 投稿 {post_num}/{total} 作成中 [{type_label}]")
        print(f"   テーマ: {item.get('title', item.get('artwork_name', ''))[:50]}")
        print("-" * 40)

        try:
            # STEP 3: コンテンツ生成（few-shot付き）
            content = generate_content(item, style_guide, post_number=post_num)

            # STEP 4: 画像参考提案（実在作品推奨）
            image_suggestion = create_image_prompt(content, item)

            # STEP 5: Notionへ保存（リレーション接続付き）
            notion_result = save_to_notion(item, content, image_suggestion)

            results.append({
                "post_number": post_num,
                "source_type": source_type,
                "title": item.get("title", item.get("artwork_name", "")),
                "tweet": content.get("main_tweet", ""),
                "notion_url": notion_result.get("page_url", ""),
                "success": not notion_result.get("error")
            })

            print(f"✅ 投稿{post_num}完了 → {notion_result.get('page_url', '')}")

            # API制限を避けるため少し待機
            if i < total - 1:
                time.sleep(3)

        except Exception as e:
            print(f"❌ 投稿{post_num}でエラー発生: {e}")
            results.append({
                "post_number": post_num,
                "source_type": source_type,
                "title": item.get("title", item.get("artwork_name", "")),
                "success": False,
                "error": str(e)
            })

    # ── 完了サマリー ────────────────────────────────────
    elapsed = round(time.time() - start_time, 1)
    success_count = sum(1 for r in results if r.get("success"))

    print(f"\n{'=' * 60}")
    print(f"🎉 完了サマリー ({elapsed}秒)")
    print("=" * 60)
    for r in results:
        status = "✅" if r.get("success") else "❌"
        type_icon = "🎨" if r.get("source_type") == "artwork" else "📰"
        print(f"{status} {type_icon} 投稿{r['post_number']}: {r.get('title', '')[:40]}")
        if r.get("success"):
            print(f"   Notion: {r.get('notion_url', '')}")
            print(f"   投稿文: {r.get('tweet', '')[:60]}...")

    print(f"\n📊 結果: {success_count}/{len(results)}件成功")
    print(f"   📰 ニュース: {len(news_items)}件 / 🎨 作品解説: {len(artwork_items)}件")
    print("=" * 60)

    # ── STEP 6: エンゲージメント取得（X APIトークンがある場合のみ）──
    if X_BEARER_TOKEN:
        print(f"\n📈 STEP 6: エンゲージメント取得（過去投稿の指標を更新）")
        print("-" * 40)
        try:
            eng_result = update_engagement()
            print(f"   更新: {eng_result.get('updated', 0)}件 / エラー: {eng_result.get('errors', 0)}件")
        except Exception as e:
            print(f"   ⚠️ エンゲージメント取得スキップ: {e}")
    else:
        print("\n  ℹ️ X_BEARER_TOKEN未設定のためエンゲージメント取得をスキップ")

    return results


if __name__ == "__main__":
    run()
