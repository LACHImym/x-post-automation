"""
エージェント⑤: Notion書き込み（DBX投稿）
全エージェントの出力をまとめてDBX投稿に保存し、
ソース元DB（DBclaude or DB作品リスト）とリレーションで接続します。
"""
import json
from datetime import datetime
from notion_client import Client
from config import (
    NOTION_API_KEY, NOTION_POSTS_DB_ID,
    NOTION_NEWS_DB_ID, NOTION_ARTWORKS_DB_ID
)


def save_to_notion(
    news_item: dict,
    content: dict,
    image_suggestion: dict
) -> dict:
    print("📝 [Agent 5] Notionへ書き込み中...")

    notion = Client(auth=NOTION_API_KEY)
    today = datetime.now().strftime("%Y-%m-%d")
    source_type = news_item.get("source_type", "news")

    # ── 投稿テキスト ──
    tweet_text = content.get("main_tweet", "")
    hashtags = content.get("hashtags", [])
    full_text = tweet_text
    if hashtags:
        full_text += "\n\n" + " ".join(hashtags)

    # ── タイトル（Notion表示用）──
    if source_type == "artwork":
        artwork_name = news_item.get("artwork_name", "")
        title = f"[作品] {artwork_name}" if artwork_name else f"[作品] {tweet_text[:30]}..."
    else:
        title = f"[ニュース] {news_item.get('title', '')[:40]}"

    # ── 画像参考情報 ──
    primary = image_suggestion.get("primary_artwork", {})
    image_note = ""
    if primary:
        image_note = f"推奨: {primary.get('name', '')} ({primary.get('artist', '')})"
        search_kw = primary.get("search_keyword", "")
        if search_kw:
            image_note += f"\n検索: {search_kw}"
    existing_url = image_suggestion.get("existing_image_url", "")
    if existing_url:
        image_note = f"画像URL: {existing_url}\n{image_note}"

    # ── プロパティ設定 ──
    # 注意: DBX投稿に実際に存在するプロパティのみ設定すること
    # （ソース元URL, リサーチ概要, 切り口メモ, 画像 はDBX投稿には無い → ページ本文に記載）
    properties = {
        "名前": {"title": [{"text": {"content": title[:100]}}]},
        "ステータス": {"status": {"name": "下書き"}},
        "日付": {"date": {"start": today}},
        "投稿案": {"rich_text": [{"text": {"content": full_text[:2000]}}]},
    }

    # ── リレーション設定 ──
    if source_type == "artwork":
        # DB作品リストのページIDとリレーション接続
        artwork_page_id = news_item.get("notion_page_id", "")
        if artwork_page_id:
            properties["DB作品リスト"] = {
                "relation": [{"id": artwork_page_id}]
            }
    else:
        # DBclaudeのページIDとリレーション接続（news_researcherで保存時にpage_idが返る場合）
        news_page_id = news_item.get("notion_page_id", "")
        if news_page_id:
            properties["DBclaude"] = {
                "relation": [{"id": news_page_id}]
            }

    # ── ページ本文（詳細情報）──
    page_content = _build_page_content(news_item, content, image_suggestion)

    try:
        response = notion.pages.create(
            parent={"database_id": NOTION_POSTS_DB_ID},
            properties=properties,
            children=page_content
        )

        page_id = response["id"]
        page_url = response.get("url", f"https://notion.so/{page_id.replace('-', '')}")

        # ── 作品解説の場合、DB作品リストの投稿ステータスを「投稿済」に更新 ──
        if source_type == "artwork":
            artwork_page_id = news_item.get("notion_page_id", "")
            if artwork_page_id:
                _update_artwork_status(notion, artwork_page_id)

        # ── ニュースの場合、DBclaudeのステータスを「出力へ」に更新 ──
        if source_type == "news":
            news_page_id = news_item.get("notion_page_id", "")
            if news_page_id:
                _update_news_status(notion, news_page_id)

        print(f"✅ [Agent 5] Notion保存完了: {page_url}")
        return {"page_id": page_id, "page_url": page_url}

    except Exception as e:
        print(f"❌ [Agent 5] Notion書き込みエラー: {e}")
        return {"page_id": "", "page_url": "", "error": str(e)}


def _update_news_status(notion: Client, page_id: str):
    """DBclaudeのステータスを「出力へ」に更新"""
    try:
        notion.pages.update(
            page_id=page_id,
            properties={
                "ステータス": {"status": {"name": "出力へ"}}
            }
        )
        print(f"  📌 DBclaudeのステータスを「出力へ」に更新")
    except Exception as e:
        print(f"  ⚠️ DBclaudeステータス更新エラー: {e}")


def _update_artwork_status(notion: Client, page_id: str):
    """DB作品リストの投稿ステータスを「投稿済」に更新"""
    try:
        notion.pages.update(
            page_id=page_id,
            properties={
                "投稿ステータス": {"select": {"name": "投稿済"}}
            }
        )
        print(f"  📌 DB作品リストのステータスを「投稿済」に更新")
    except Exception as e:
        print(f"  ⚠️ ステータス更新エラー: {e}")


def _build_page_content(news_item, content, image_suggestion) -> list:
    """Notionページの本文ブロックを構築"""
    source_type = news_item.get("source_type", "news")
    tweet_text = content.get("main_tweet", "")
    hashtags = content.get("hashtags", [])

    blocks = []

    # ── 投稿テキスト ──
    blocks.append(_heading("投稿テキスト", 1))
    blocks.append(_paragraph(tweet_text))
    if hashtags:
        blocks.append(_paragraph(" ".join(hashtags)))
    blocks.append(_divider())

    # ── ソース情報（プロパティに無い項目をページ本文に記載）──
    source_url = news_item.get("url", "")
    summary = news_item.get("summary", "")
    angle = news_item.get("art_business_angle", "")
    if source_url or summary or angle:
        blocks.append(_heading("リサーチ情報", 2))
        if source_url:
            blocks.append(_paragraph(f"ソース元URL: {source_url}"))
        if summary:
            blocks.append(_paragraph(f"リサーチ概要: {summary[:2000]}"))
        if angle:
            blocks.append(_paragraph(f"切り口メモ: {angle[:2000]}"))
        blocks.append(_divider())

    # ── 投稿戦略 ──
    blocks.append(_heading("投稿戦略", 2))
    hook = content.get("hook", "")
    cta = content.get("cta", "")
    if hook:
        blocks.append(_paragraph(f"フック: {hook}"))
    if cta:
        blocks.append(_paragraph(f"CTA: {cta}"))
    blocks.append(_divider())

    # ── リサーチ詳細 ──
    if source_type == "artwork":
        blocks.append(_heading("作品情報", 1))
        artwork_name = news_item.get("artwork_name", "")
        artist_name = news_item.get("artist_name", "")
        year = news_item.get("year", "")
        if artwork_name:
            blocks.append(_paragraph(f"作品名: {artwork_name}"))
        if artist_name:
            blocks.append(_paragraph(f"芸術家: {artist_name}"))
        if year:
            blocks.append(_paragraph(f"制作年: {year}"))
    else:
        blocks.append(_heading("記事分析", 1))
        blocks.append(_paragraph(f"タイトル: {news_item.get('title', '')}"))
        url = news_item.get("url", "")
        if url:
            blocks.append(_paragraph(f"URL: {url}"))

    # 要約
    summary = news_item.get("summary", "")
    if summary:
        blocks.append(_heading("概要", 3))
        blocks.append(_paragraph(summary))

    # 要点
    key_facts = news_item.get("key_facts", [])
    if key_facts:
        blocks.append(_heading("要点", 3))
        for fact in key_facts:
            blocks.append(_bulleted_list(fact))

    # 背景
    context = news_item.get("context", "")
    if context:
        blocks.append(_heading("背景", 3))
        blocks.append(_paragraph(context))

    # 論争・議論
    controversy = news_item.get("controversy_or_debate", "")
    if controversy:
        blocks.append(_heading("論争・議論", 3))
        blocks.append(_paragraph(controversy))

    blocks.append(_divider())

    # ── 画像参考提案 ──
    blocks.append(_heading("画像参考提案", 2))
    primary = image_suggestion.get("primary_artwork", {})
    if primary:
        blocks.append(_paragraph(
            f"推奨: {primary.get('name', '')} / {primary.get('artist', '')} ({primary.get('year', '')})"
        ))
        blocks.append(_paragraph(f"理由: {primary.get('reason', '')}"))
        blocks.append(_paragraph(f"検索キーワード: {primary.get('search_keyword', '')}"))

    # 代替案
    alternatives = image_suggestion.get("alternatives", [])
    if alternatives:
        blocks.append(_heading("代替画像候補", 3))
        for alt in alternatives:
            blocks.append(_bulleted_list(
                f"{alt.get('name', '')} / {alt.get('artist', '')} - {alt.get('reason', '')}"
            ))

    # 画像注意点
    image_note = image_suggestion.get("image_note", "")
    if image_note:
        blocks.append(_paragraph(f"注意点: {image_note}"))

    # 既存画像URL
    existing_url = image_suggestion.get("existing_image_url", "")
    if existing_url:
        blocks.append(_paragraph(f"既存画像URL: {existing_url}"))

    return blocks


# ── Notionブロックヘルパー ──

def _heading(text: str, level: int = 1) -> dict:
    type_map = {1: "heading_1", 2: "heading_2", 3: "heading_3"}
    t = type_map.get(level, "heading_2")
    return {"object": "block", "type": t, t: {"rich_text": [{"text": {"content": text[:2000]}}]}}

def _paragraph(text: str) -> dict:
    return {"object": "block", "type": "paragraph",
            "paragraph": {"rich_text": [{"text": {"content": (text or "")[:2000]}}]}}

def _bulleted_list(text: str) -> dict:
    return {"object": "block", "type": "bulleted_list_item",
            "bulleted_list_item": {"rich_text": [{"text": {"content": (text or "")[:2000]}}]}}

def _divider() -> dict:
    return {"object": "block", "type": "divider", "divider": {}}
