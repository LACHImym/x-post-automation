"""
エージェント②: リサーチ（2モード対応）
- ニュースモード: Tavily APIでアート界の最新ニュースを検索・分析 → DBclaudeに保存
- 作品解説モード: NotionのDB作品リストから未使用ネタを取得 → Tavilyで深掘り
"""
import json
from tavily import TavilyClient
from groq import Groq
from notion_client import Client
from config import (
    GROQ_API_KEY, GROQ_MODEL, TAVILY_API_KEY, NOTION_API_KEY,
    NOTION_NEWS_DB_ID, NOTION_ARTWORKS_DB_ID, ACCOUNT_PROFILE,
    NEWS_POSTS, ARTWORK_POSTS
)


def research_news(account_trends: dict = None) -> dict:
    """ニュースモードのリサーチを実行し、結果をDBclaudeに保存"""
    print("📰 [Agent 2] ニュースリサーチ開始...")
    tavily = TavilyClient(api_key=TAVILY_API_KEY)
    client = Groq(api_key=GROQ_API_KEY)
    notion = Client(auth=NOTION_API_KEY)

    # ── 検索 ──
    search_queries = [
        "art exhibition opening 2026",
        "美術展 開催 2026年",
        "art auction record sale 2026",
        "digital art AI technology contemporary",
        "contemporary art news museum gallery",
        "現代アート 展覧会 ギャラリー 新作",
    ]

    all_results = []
    for query in search_queries:
        try:
            results = tavily.search(
                query=query, search_depth="advanced", max_results=5,
                include_domains=[
                    "tokyoartbeat.com", "artnet.com", "artnews.com",
                    "nytimes.com", "theguardian.com", "bijutsutecho.com",
                    "artsy.net", "designboom.com", "christies.com",
                    "sothebys.com", "frieze.com", "hyperallergic.com",
                ],
            )
            all_results.extend(results.get("results", []))
        except Exception as e:
            print(f"  ⚠️ 検索エラー: {e}")

    # 補完検索
    for query in ["art exhibition 2026 must see", "アート ニュース 注目 2026"]:
        try:
            results = tavily.search(
                query=query, search_depth="advanced", max_results=5,
                exclude_domains=["wikipedia.org"],
            )
            all_results.extend(results.get("results", []))
        except Exception as e:
            print(f"  ⚠️ 補完検索エラー: {e}")

    # URL重複除去 & カテゴリページ除外
    seen_urls = set()
    filtered = []
    for r in all_results:
        url = r.get("url", "")
        if "/topics/" in url or "/tag/" in url or "/category/" in url:
            continue
        if url not in seen_urls:
            seen_urls.add(url)
            filtered.append(r)

    print(f"  📊 {len(filtered)}件の記事候補を取得")

    # ── LLMで選定 ──
    news_text = json.dumps(
        [{"title": r.get("title"), "url": r.get("url"), "content": r.get("content", "")[:400]}
         for r in filtered[:20]],
        ensure_ascii=False
    )

    select_prompt = f"""あなたは「美術愛好家や知的好奇心の高い層に向けて、美術史の奥深さを伝える」X（旧Twitter）の専門キュレーターです。
以下のニュース一覧から、最もフォロワーの知的好奇心を刺激するニュースを{NEWS_POSTS}つ厳選してください。

【ターゲット】美術展に頻繁に足を運ぶ愛好家、歴史や文化的背景に興味がある教養層。
【選定の絶対基準（以下を満たすものを高く評価）】
1. 単一のテーマ（1つの作品、1人の作家、1つの新発見や研究論文）を深く掘り下げた記事であること。
2. 「〇〇年の展覧会まとめ」「〇〇選」などのリスト型・まとめ記事は絶対に選ばないこと。
3. 新たな学術的発見、修復による新事実、真贋の判明、歴史的背景の再評価など、ディープな事実が含まれていること。

【ニュース一覧】
{news_text}

JSON形式のみで出力：
{{
  "selected_news": [
    {{"title": "ニュースタイトル", "url": "元記事URL", "brief": "選定理由と記事の具体的なハイライト（1行）"}}
  ]
}}"""

    try:
        resp = client.chat.completions.create(
            model=GROQ_MODEL,
            messages=[{"role": "user", "content": select_prompt}],
            temperature=0.5,
            response_format={"type": "json_object"}
        )
        selected = json.loads(resp.choices[0].message.content)
        news_list = selected.get("selected_news", [])[:NEWS_POSTS]
    except Exception as e:
        print(f"  ❌ 選定エラー: {e}")
        return []

    # ── 記事全文抽出 + 深掘り分析 ──
    urls = [n.get("url") for n in news_list if n.get("url")]
    extracted_contents = {}
    try:
        extract_result = tavily.extract(urls=urls)
        for item in extract_result.get("results", []):
            extracted_contents[item.get("url", "")] = item.get("raw_content", "")[:6000]
    except Exception as e:
        print(f"  ⚠️ 記事抽出エラー: {e}")

    enriched_news = []
    for news in news_list:
        url = news.get("url", "")
        article_text = extracted_contents.get(url, "")
        analysis = _analyze_article(client, news, url, article_text)
        analysis["source_type"] = "news"
        enriched_news.append(analysis)

        # ── DBclaudeに保存 ──
        try:
            db_response = notion.pages.create(
                parent={"database_id": NOTION_NEWS_DB_ID},
                properties={
                    "名前": {"title": [{"text": {"content": analysis.get("title", "")[:100]}}]},
                    "ステータス": {"status": {"name": "未着手"}},
                    "ソース元URL": {"url": url or None},
                    "リサーチ概要": {"rich_text": [{"text": {"content": analysis.get("summary", "")[:2000]}}]},
                    "切り口メモ": {"rich_text": [{"text": {"content": analysis.get("art_business_angle", "")[:2000]}}]},
                }
            )
            # リレーション接続用にpage_idを保持
            analysis["notion_page_id"] = db_response["id"]
            print(f"  💾 DBclaudeに保存: {analysis.get('title', '')[:40]}...")
        except Exception as e:
            print(f"  ⚠️ DBclaude保存エラー: {e}")

    print(f"✅ [Agent 2] ニュース{len(enriched_news)}件を選定・分析・保存完了")
    return enriched_news


def research_artwork(account_trends: dict = None) -> list:
    """作品解説モードのリサーチ: DB作品リストから未使用ネタを取得し、Tavilyで深掘り"""
    print("🎨 [Agent 2] 作品解説リサーチ開始...")
    notion = Client(auth=NOTION_API_KEY)
    tavily = TavilyClient(api_key=TAVILY_API_KEY)
    client = Groq(api_key=GROQ_API_KEY)

    # ── DB作品リストから未使用ネタをARTWORK_POSTS件取得 ──
    try:
        response = notion.databases.query(
            database_id=NOTION_ARTWORKS_DB_ID,
            filter={
                "property": "投稿ステータス",
                "select": {"equals": "未使用"}
            },
            page_size=ARTWORK_POSTS
        )
    except Exception as e:
        print(f"  ❌ DB作品リスト読み取りエラー: {e}")
        return []

    artwork_pages = response.get("results", [])
    if not artwork_pages:
        print("  ⚠️ DB作品リストに未使用のネタがありません")
        return []

    enriched_artworks = []

    for page in artwork_pages:
        props = page.get("properties", {})
        page_id = page["id"]

        # 基本情報を取得
        name_prop = props.get("名前", {}).get("title", [])
        artwork_name = name_prop[0].get("plain_text", "") if name_prop else ""

        year_prop = props.get("制作年", {}).get("rich_text", [])
        year = year_prop[0].get("plain_text", "") if year_prop else ""

        overview_prop = props.get("概要", {}).get("rich_text", [])
        overview = overview_prop[0].get("plain_text", "") if overview_prop else ""

        original_prop = props.get("原題", {}).get("rich_text", [])
        original_title = original_prop[0].get("plain_text", "") if original_prop else ""

        image_url_prop = props.get("画像URL", {}).get("url")
        google_drive_prop = props.get("googleDRIVE", {}).get("url")

        # ── リレーション先から芸術家情報を取得 ──
        artist_info = _fetch_artist_info(notion, props)

        print(f"  🔍 リサーチ中: {artwork_name} ({year})")

        # ── Tavilyで作品のトリビア・裏話を検索 ──
        search_query = f"{artwork_name} {original_title} 美術 トリビア 裏話 秘密"
        article_text = ""
        source_url = ""
        try:
            results = tavily.search(
                query=search_query, search_depth="advanced", max_results=5,
                exclude_domains=["wikipedia.org"]
            )
            search_results = results.get("results", [])
            if search_results:
                source_url = search_results[0].get("url", "")
                # 上位結果の内容を結合
                article_text = "\n\n".join(
                    r.get("content", "")[:1500] for r in search_results[:3]
                )
        except Exception as e:
            print(f"    ⚠️ 検索エラー: {e}")

        # ── LLMで作品解説を深掘り分析 ──
        analyze_prompt = f"""あなたは美術史の深い知識を持つリサーチャーです。以下の作品情報とリサーチ結果から、X投稿用の「作品解説」素材を作成してください。

【最も反響が大きい投稿パターン（以下のどれかに当てはまる切り口を探すこと）】
1. 身近な接点型: 「サイゼリヤの壁画は実は…」のように日常に潜むアートの接点を発見する
2. 常識覆し型: 誰もが知る名画の「実は〇〇だった」という意外な真実
3. 人間ドラマ型: 画家の愛憎・嫉妬・破産・狂気など生々しい人間の物語
4. 科学×アート型: X線調査・修復・顔料分析など科学的アプローチで判明した事実
5. 時代の鏡型: その作品が生まれた社会情勢・事件と作品の関係

【作品情報】
作品名: {artwork_name}
原題: {original_title}
制作年: {year}
概要: {overview}

【芸術家情報】
{json.dumps(artist_info, ensure_ascii=False, indent=2) if artist_info else "（情報なし）"}

【リサーチ結果】
{article_text[:4000] if article_text else "（外部情報なし。作品情報と芸術家情報から分析してください）"}

以下のJSON形式で出力してください：
{{
  "title": "作品名（日本語）",
  "url": "{source_url}",
  "summary": "この作品で最も読者の知的好奇心を刺激するポイント。一般論ではなく、この作品固有の具体的エピソードを含めること（300字以内）",
  "key_facts": [
    "専門家しか知らないマニアックな事実（技法・素材・制作過程に関する具体的情報）",
    "画家の人間ドラマ（この作品を描いた時期の画家の私生活・精神状態・人間関係）",
    "現代との意外な接点（この作品が現代の文化・ビジネス・日常にどう影響しているか）",
    "数字で語れる事実（オークション価格、制作期間、サイズ、来場者数などの具体的数値）",
    "知られざるエピソード（盗難・損傷・発見・論争など作品にまつわるドラマ）"
  ],
  "context": "この作品が生まれた時代の具体的な出来事（戦争・革命・疫病・技術革新など）と作品の関係（200字以内）",
  "art_business_angle": "この作品から現代人が学べる『ものの見方』や『感性の磨き方』（200字以内）",
  "controversy_or_debate": "この作品にまつわる論争・スキャンダル・未解決の謎（なければ空文字）",
  "market_impact": "",
  "relevance_reason": "美術展に足を運ぶ愛好家や教養層が、なぜ今この作品に興味を持つのかの理由",
  "artwork_name": "{artwork_name}",
  "artist_name": "{artist_info.get('name', '')}",
  "year": "{year}",
  "image_url": "{image_url_prop or google_drive_prop or ''}"
}}"""

        try:
            resp = client.chat.completions.create(
                model=GROQ_MODEL,
                messages=[{"role": "user", "content": analyze_prompt}],
                temperature=0.4,
                response_format={"type": "json_object"}
            )
            analysis = json.loads(resp.choices[0].message.content)
            analysis["source_type"] = "artwork"
            analysis["notion_page_id"] = page_id
            enriched_artworks.append(analysis)
        except Exception as e:
            print(f"    ⚠️ 分析エラー: {e}")

    print(f"✅ [Agent 2] 作品解説{len(enriched_artworks)}件のリサーチ完了")
    return enriched_artworks


def _analyze_article(client, news: dict, url: str, article_text: str) -> dict:
    """ニュース記事をLLMで深掘り分析"""
    if not article_text:
        return {
            "title": news.get("title", ""), "url": url,
            "summary": news.get("brief", ""), "key_facts": [],
            "context": "", "art_business_angle": "",
            "controversy_or_debate": "", "market_impact": "",
            "relevance_reason": ""
        }

    print(f"  🔍 深掘り分析中: {news.get('title', '')[:40]}...")
    analyze_prompt = f"""あなたは美術史と現代カルチャーに精通したリサーチャーです。以下の記事を深く分析し、X投稿の素材となる構造化レポートを日本語で作成してください。

【分析の指針】
- 記事の表面的な要約ではなく、「この記事の核心は何か」「なぜこれが重要なのか」を掘り下げること
- 美術史の文脈（過去の類似事例、関連する芸術運動、影響を受けた/与えた作家）を補足すること
- 読者が「へぇ、知らなかった！」と思える具体的なディテールを優先的に抽出すること

【記事タイトル】{news.get('title', '')}
【記事URL】{url}
【記事本文】
{article_text}

以下のJSON形式で出力してください：
{{
  "title": "記事タイトル（日本語訳も含む）",
  "url": "{url}",
  "summary": "この記事で最も驚くべき事実・発見を中心にした要約。一般的な説明ではなく核心を突くこと（300字以内）",
  "key_facts": [
    "記事中の最も意外な事実（具体的な数字・名前・日付を含めること）",
    "美術史的に重要な文脈（この出来事が美術史上どんな意味を持つか）",
    "関連する歴史的エピソード（過去の類似事例や対比できる出来事）",
    "専門家や関係者の注目すべき発言・見解（あれば引用を含む）",
    "記事には明示されていないが、読者が知ると面白い補足情報"
  ],
  "context": "なぜ今このニュースが出てきたのか。直近の美術界の動向や社会的背景との関連（200字以内）",
  "art_business_angle": "このニュースから現代人が学べる『ものの見方』や『感性の磨き方』。安易なビジネス用語は使わず、純粋な教養・知的好奇心の観点で（200字以内）",
  "controversy_or_debate": "この話題に関する論争・異なる見解・未解決の問い（なければ空文字）",
  "market_impact": "アート市場・美術館運営・文化政策への影響（なければ空文字）",
  "relevance_reason": "美術愛好家や教養層のフォロワーが、この話題をシェアしたくなる具体的な理由"
}}"""

    try:
        resp = client.chat.completions.create(
            model=GROQ_MODEL,
            messages=[{"role": "user", "content": analyze_prompt}],
            temperature=0.3,
            response_format={"type": "json_object"}
        )
        return json.loads(resp.choices[0].message.content)
    except Exception as e:
        print(f"    ⚠️ 分析エラー: {e}")
        return {
            "title": news.get("title", ""), "url": url,
            "summary": news.get("brief", ""), "key_facts": [],
            "context": "", "art_business_angle": "",
            "controversy_or_debate": "", "market_impact": "",
            "relevance_reason": ""
        }


def _fetch_artist_info(notion, props: dict) -> dict:
    """DB作品リストのリレーションからDB芸術家リストの情報を取得"""
    try:
        artist_relation = props.get("DB芸術家リスト", {}).get("relation", [])
        if not artist_relation:
            return {}

        artist_page_id = artist_relation[0].get("id", "")
        if not artist_page_id:
            return {}

        artist_page = notion.pages.retrieve(page_id=artist_page_id)
        artist_props = artist_page.get("properties", {})

        name_prop = artist_props.get("名前", {}).get("title", [])
        name = name_prop[0].get("plain_text", "") if name_prop else ""

        era = artist_props.get("時代", {}).get("select", {})
        era_name = era.get("name", "") if era else ""

        country = artist_props.get("生誕国", {}).get("select", {})
        country_name = country.get("name", "") if country else ""

        birth = artist_props.get("生誕", {}).get("number")
        death = artist_props.get("死没", {}).get("number")

        points_prop = artist_props.get("要点", {}).get("rich_text", [])
        points = points_prop[0].get("plain_text", "") if points_prop else ""

        categories = artist_props.get("カテゴリ", {}).get("multi_select", [])
        category_names = [c.get("name", "") for c in categories]

        return {
            "name": name,
            "era": era_name,
            "country": country_name,
            "birth": birth,
            "death": death,
            "points": points,
            "categories": category_names
        }

    except Exception as e:
        print(f"    ⚠️ 芸術家情報取得エラー: {e}")
        return {}
