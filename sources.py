"""Public feeds, publisher roles and narrowly scoped metadata listings."""

SOURCES = []


def source(id_, name, site, group, language="en", feeds=(), **options):
    SOURCES.append({
        "id": id_, "name": name, "site": site, "group": group,
        "language": language, "feeds": feeds, "public_rss": bool(feeds),
        **options,
    })


# Direct publishers outrank industry media and Telegram when a story is repeated.
source("titan-projects", "ТИТАН-2 · проекты", "https://titan2.ru", "builders", "ru",
       listing="/news/novosti-proektov", article_path=r"^/news/novosti-proektov/(?:[^/]+/)*\d+-", primary=True, company="titan")
source("titan-news", "ТИТАН-2 · новости", "https://titan2.ru", "builders", "ru",
       listing="/news", article_path=r"^/news/(?:[^/]+/)*\d+-", primary=True, company="titan")
source("titan-en", "ТИТАН-2 · English", "https://www.titan2.ru", "builders",
       listing="/en/media-press", article_path=r"^/en/(?:[^/]+/)+\d+-", primary=True, company="titan")
source("ase", "Атомстройэкспорт", "https://www.ase-ec.ru", "builders", "ru",
       primary=True, company="ase")
source("cnnc", "CNNC · English", "https://en.cnnc.com.cn", "china",
       listing="/latest.html", article_path=r"^/20\d\d-\d\d/\d\d/c_\d+\.htm$", primary=True, company="cnnc")
source("cnnc-zh", "CNNC · 中文", "https://www.cnnc.com.cn", "china", "zh",
       article_path=r"^/cnnc/(?:[^/]+/)+[^/]+\.(?:html?|shtml)$", primary=True, company="cnnc")
source("cgn", "CGN Power", "https://en.cgnp.com.cn", "china",
       listing="/encgnp/index.shtml", article_path=r"^/encgnp/[^/]+/20\d\d-\d\d/\d\d/.+\.shtml$", primary=True, company="cgn")
source("cgn-releases", "CGN · пресс-релизы", "https://en.cgnpc.com.cn", "china",
       listing="/encgn/pressReleases/", article_path=r"^/encgn/(?:[^/]+/)+[^/]+\.shtml$", primary=True, company="cgn")
source("cgn-zh", "CGN · 中文", "https://www.cgnpc.com.cn", "china", "zh",
       listing="/cgn/c100944/jtyw_all.shtml", article_path=r"^/cgn/c100944/20\d\d-\d\d/\d\d/content_.+\.shtml$", primary=True, company="cgn")
source("huaneng", "China Huaneng", "https://www.chng.com.cn", "china", "zh",
       article_path=r"^/.+(?:20\d{2}|/content/).+\.(?:html?|shtml)$", primary=True, company="huaneng")
source("cnec", "CNEC", "https://www.cnecc.com", "china", "zh",
       article_path=r"^/.+\.(?:html?|shtml)$", primary=True, company="cnec")
source("cni23", "CNI23", "https://www.cni23.com", "china", "zh",
       article_path=r"^/.+\.(?:html?|shtml)$", primary=True, company="cni23")
source("cnhx", "CNHX / Huaxing", "https://www.cnhxcc.com.cn", "china", "zh",
       article_path=r"^/.+\.(?:html?|shtml)$", primary=True, company="cnhx")
source("ceec", "Energy China", "https://en.ceec.net.cn", "china",
       article_path=r"^/art/20\d\d/\d+/\d+/art_\d+_\d+\.html$", primary=True, company="ceec")
source("powerchina", "POWERCHINA", "https://en.powerchina.cn", "china",
       listing="/news.html", article_path=r"^/20\d\d-\d\d/\d\d/(?:c_|content_)?\d+\.htm$", primary=True, company="powerchina")
source("powerchina-ne", "POWERCHINA Nuclear", "https://www.powerchina-ne.com", "china", "zh",
       article_path=r"^/.+\.(?:html?|shtml)$", primary=True, company="powerchina-ne")
source("nrc", "NRC", "https://www.nrc.gov", "regulators", feeds=("https://www.nrc.gov/public-involve/rss.html?feed=news",),
       listing="/public-involve/rss-feeds", primary=True)
source("iaea", "IAEA", "https://www.iaea.org", "regulators", feeds=("https://www.iaea.org/feeds/topnews",), primary=True)
source("rostechnadzor", "Ростехнадзор", "https://www.gosnadzor.ru", "regulators", "ru",
       listing="/news/", article_path=r"^/news/(?:[^/]+/)*\d+/?$", primary=True)
source("belaes", "Белорусская АЭС", "https://belaes.by", "regulators", "ru",
       listing="/ru/novosti.html", article_path=r"^/ru/.+/\d+-.+\.html$", primary=True)
source("atomic-energy", "Атомная энергия 2.0", "https://www.atomic-energy.ru", "industry", "ru",
       ("https://www.atomic-energy.ru/news/rss.xml",))
source("atominfo", "AtomInfo.Ru", "http://atominfo.ru", "industry", "ru", ("http://atominfo.ru/news50.xml",))
source("atom-media", "Атом Медиа", "https://atommedia.online", "industry", "ru",
       article_path=r"^/(?:media|news|materials|content|press-releases)/[^/]+")
source("energyland", "Energyland.info", "https://energyland.info", "industry", "ru",
       listing="/news", article_path=r"^/news-show-[^/]+", article_hosts=("open.energyland.info",))
source("metalinfo", "MetalInfo", "https://www.metalinfo.ru", "industry", "ru",
       listing="/ru/news/", article_path=r"^/ru/news/\d+/?$")
source("armtorg", "Armtorg", "https://armtorg.ru", "industry", "ru",
       listing="/news/", article_path=r"^/news/\d+/?$")
source("world-nuclear-news", "World Nuclear News", "https://world-nuclear-news.org", "industry",
       feeds=("https://world-nuclear-news.org/rss", "https://world-nuclear-news.org/?rss=feed", "https://www.world-nuclear-news.org/rss"),
       image_listing="/", article_path=r"^/articles/[^/]+/?$")
source("nucnet", "NucNet", "https://www.nucnet.org", "industry",
       feeds=("https://www.nucnet.org/feed.rss", "https://www.nucnet.org/feed", "https://www.nucnet.org/rss"),
       article_path=r"^/news/[^/]+$")
source("nei", "Nuclear Engineering International", "https://www.neimagazine.com", "industry",
       article_path=r"^/news/[^/]+/?$")
source("nnn", "Nuclear News Network", "https://www.nuclearnewsnetwork.com", "industry",
       listing="/news", article_path=r"^/news/[^/]+/?$")
source("smrintel", "SMR Intel", "https://smrintel.com", "science",
       listing="/news/", article_path=r"^/news/[^/]+/?$")
source("world-energy", "World Energy", "https://www.world-energy.org", "industry",
       listing="/nuclear-power", article_path=r"^/article/\d+\.html$")
source("china-nea", "Китайская ядерная ассоциация", "https://www.china-nea.cn", "industry", "zh",
       article_path=r"^/.+\.(?:html?|shtml)$")
source("ans", "ANS Nuclear Newswire", "https://www.ans.org", "science",
       feeds=("https://www.ans.org/news/feed",), listing="/news/", article_path=r"^/news/[^/]+/step-\d+/?$")
source("nrs", "Ядерная и радиационная безопасность", "https://www.secnrs.ru", "science", "ru",
       listing="/news/", article_path=r"^/news/\d+/?$")
source("radioactive-waste", "Радиоактивные отходы", "https://radwaste-journal.ru", "science", "ru")
source("rosatom", "Росатом", "https://rosatom.ru", "companies", "ru",
       ("https://rosatom.ru/upload/iblock_rss_38.xml",), telegram="https://t.me/s/rosatomru", primary=True)
source("rosenergoatom", "Росэнергоатом", "https://rosenergoatom.ru", "companies", "ru",
       ("https://rosenergoatom.ru/zhurnalistam/news/rss/",), telegram="https://t.me/s/rosenergoatom", primary=True)
source("atomnaya-stroyka", "Атомная стройка", "https://t.me/atomnaya_stroyka", "industry", "ru",
       telegram="https://t.me/s/atomnaya_stroyka")
